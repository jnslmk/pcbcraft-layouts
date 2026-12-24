#!/usr/bin/env python3
"""Reusable geometry, routing, and PCBCraft tooling audit for any PCBCraft project.

Connects to a PCBCraft project folder or .pc archive via `pcbcraft-cli mcp`
(or an already-running desktop editor via `--connect` / `--connection-file`),
inspects the native board geometry, and reports objective Layer 3 metrics:

  - Stackup completeness (catches missing thicknesses before power analyses)
  - Track length per layer, bottom-layer share, and long non-GND bottom runs
  - Micro-segments (< 0.1 mm) that trigger PCBCraft zone-fill `Budget` errors
  - Cross-layer ground-plane crossings (Top signal vs. Bottom non-GND tracks)
  - Tight non-GND via-row clusters that slot the reference plane
  - GND return-via proximity to non-GND layer-transition vias
  - Unexpected vias inside SMD pads (distinguishing exposed thermal pads)
  - Copper-to-board-edge clearance, mounting-hole keepouts, and custom keepouts
  - Component-to-edge clearances (< 2.5 mm rail check) and connector body gaps
  - Decoupling-capacitor proximity to IC power pins and local GND vias
  - Optional PCBCraft `pcb.check_assembly`, `pcb.refill_zones`, and `pcb.check_design`

Uses only the Python 3 standard library and `pcbcraft-cli` from PATH.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import math
import subprocess
import sys
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

NM_PER_MM = 1_000_000.0
DEFAULT_SHORT_SEGMENT_MM = 0.1
DEFAULT_LONG_BCU_RUN_MM = 10.0
DEFAULT_EDGE_COMPONENT_MM = 2.5
DEFAULT_CONNECTOR_GAP_MM = 2.0
DEFAULT_EXPOSED_PAD_AREA_MM2 = 1.5
EPS = 1e-6


class MCPClient:
    """Minimal stdio JSON-RPC client for `pcbcraft-cli mcp`."""

    def __init__(self, argv: list[str]) -> None:
        self.proc = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        self._id = 0
        self.request(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "pcbcraft-audit-board", "version": "1.0"},
            },
        )
        assert self.proc.stdin is not None
        self.proc.stdin.write(
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n"
        )
        self.proc.stdin.flush()

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self._id += 1
        req_id = self._id
        self.proc.stdin.write(
            json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}) + "\n"
        )
        self.proc.stdin.flush()
        while True:
            line = self.proc.stdout.readline()
            if not line:
                err = self.proc.stderr.read() if self.proc.stderr else ""
                raise RuntimeError(f"pcbcraft-cli MCP closed unexpectedly: {err.strip()}")
            msg = json.loads(line)
            if msg.get("id") == req_id:
                if "error" in msg:
                    raise RuntimeError(f"MCP error: {msg['error']}")
                return msg["result"]

    def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = self.request("tools/call", {"name": tool, "arguments": arguments})
        text = "\n".join(item.get("text", "") for item in result.get("content", []))
        if result.get("isError"):
            raise RuntimeError(text[:2000])
        return json.loads(text)

    def close(self) -> None:
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        finally:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()


@dataclass(frozen=True)
class PadGeom:
    ref: str
    pad: str
    net: str | None
    x: float
    y: float
    w: float
    h: float
    shape: str
    is_smd: bool
    layers: tuple[str, ...]

    @property
    def area(self) -> float:
        if self.shape == "circle":
            return math.pi * (self.w / 2.0) * (self.h / 2.0)
        return self.w * self.h


@dataclass(frozen=True)
class TrackSeg:
    id: str
    layer_id: str
    layer_name: str
    ax: float
    ay: float
    bx: float
    by: float
    width: float
    net: str | None

    @property
    def length(self) -> float:
        return math.hypot(self.bx - self.ax, self.by - self.ay)


@dataclass(frozen=True)
class ViaGeom:
    id: str
    x: float
    y: float
    diameter: float
    drill: float
    net: str | None


def nm_to_mm(val: int | float) -> float:
    return float(val) / NM_PER_MM


def transform_local_point(
    lx: float, ly: float, ox: float, oy: float, rot_deg: float, side: str
) -> tuple[float, float]:
    """Transform footprint-local mm coords to PCBCraft board coords (Y-down, CCW positive)."""
    if side == "back":
        lx = -lx
    rad = math.radians(rot_deg)
    c, s = math.cos(rad), math.sin(rad)
    rx = lx * c + ly * s
    ry = -lx * s + ly * c
    return ox + rx, oy + ry


def point_seg_dist(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    t = 0.0 if denom == 0.0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / denom))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _orient(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _on_segment(ax: float, ay: float, bx: float, by: float, px: float, py: float) -> bool:
    return (
        min(ax, bx) - EPS <= px <= max(ax, bx) + EPS
        and min(ay, by) - EPS <= py <= max(ay, by) + EPS
    )


def segments_intersect(
    ax: float, ay: float, bx: float, by: float, cx: float, cy: float, dx: float, dy: float
) -> bool:
    if (
        max(ax, bx) < min(cx, dx) - EPS
        or max(cx, dx) < min(ax, bx) - EPS
        or max(ay, by) < min(cy, dy) - EPS
        or max(cy, dy) < min(ay, by) - EPS
    ):
        return False
    o1 = _orient(ax, ay, bx, by, cx, cy)
    o2 = _orient(ax, ay, bx, by, dx, dy)
    o3 = _orient(cx, cy, dx, dy, ax, ay)
    o4 = _orient(cx, cy, dx, dy, bx, by)
    if (o1 > EPS and o2 < -EPS or o1 < -EPS and o2 > EPS) and (
        o3 > EPS and o4 < -EPS or o3 < -EPS and o4 > EPS
    ):
        return True
    if abs(o1) <= EPS and _on_segment(ax, ay, bx, by, cx, cy):
        return True
    if abs(o2) <= EPS and _on_segment(ax, ay, bx, by, dx, dy):
        return True
    if abs(o3) <= EPS and _on_segment(cx, cy, dx, dy, ax, ay):
        return True
    if abs(o4) <= EPS and _on_segment(cx, cy, dx, dy, bx, by):
        return True
    return False


def seg_seg_dist(
    ax: float, ay: float, bx: float, by: float, cx: float, cy: float, dx: float, dy: float
) -> float:
    if segments_intersect(ax, ay, bx, by, cx, cy, dx, dy):
        return 0.0
    return min(
        point_seg_dist(ax, ay, cx, cy, dx, dy),
        point_seg_dist(bx, by, cx, cy, dx, dy),
        point_seg_dist(cx, cy, ax, ay, bx, by),
        point_seg_dist(dx, dy, ax, ay, bx, by),
    )


def point_box_dist(x: float, y: float, box: tuple[float, float, float, float]) -> float:
    x0, y0, x1, y1 = box
    return math.hypot(max(x0 - x, 0.0, x - x1), max(y0 - y, 0.0, y - y1))


def seg_box_dist(
    ax: float, ay: float, bx: float, by: float, box: tuple[float, float, float, float]
) -> float:
    x0, y0, x1, y1 = box
    if (x0 <= ax <= x1 and y0 <= ay <= y1) or (x0 <= bx <= x1 and y0 <= by <= y1):
        return 0.0
    edges = (
        (x0, y0, x1, y0),
        (x1, y0, x1, y1),
        (x1, y1, x0, y1),
        (x0, y1, x0, y0),
    )
    return min(seg_seg_dist(ax, ay, bx, by, *e) for e in edges)


def box_box_dist(
    a: tuple[float, float, float, float], b: tuple[float, float, float, float]
) -> float:
    dx = max(b[0] - a[2], a[0] - b[2], 0.0)
    dy = max(b[1] - a[3], a[1] - b[3], 0.0)
    return math.hypot(dx, dy)


def pad_point_dist(px: float, py: float, pad: PadGeom) -> float:
    if pad.shape == "circle" or (pad.shape == "oval" and abs(pad.w - pad.h) < EPS):
        return max(math.hypot(px - pad.x, py - pad.y) - min(pad.w, pad.h) / 2.0, 0.0)
    if pad.shape == "oval":
        r = min(pad.w, pad.h) / 2.0
        if pad.w > pad.h:
            half = (pad.w - pad.h) / 2.0
            return max(point_seg_dist(px, py, pad.x - half, pad.y, pad.x + half, pad.y) - r, 0.0)
        half = (pad.h - pad.w) / 2.0
        return max(point_seg_dist(px, py, pad.x, pad.y - half, pad.x, pad.y + half) - r, 0.0)
    return math.hypot(max(abs(px - pad.x) - pad.w / 2.0, 0.0), max(abs(py - pad.y) - pad.h / 2.0, 0.0))


def pad_seg_dist(ax: float, ay: float, bx: float, by: float, pad: PadGeom) -> float:
    if pad.shape == "circle" or (pad.shape == "oval" and abs(pad.w - pad.h) < EPS):
        return max(point_seg_dist(pad.x, pad.y, ax, ay, bx, by) - min(pad.w, pad.h) / 2.0, 0.0)
    if pad.shape == "oval":
        r = min(pad.w, pad.h) / 2.0
        if pad.w > pad.h:
            half = (pad.w - pad.h) / 2.0
            return max(seg_seg_dist(ax, ay, bx, by, pad.x - half, pad.y, pad.x + half, pad.y) - r, 0.0)
        half = (pad.h - pad.w) / 2.0
        return max(seg_seg_dist(ax, ay, bx, by, pad.x, pad.y - half, pad.x, pad.y + half) - r, 0.0)
    pbox = (pad.x - pad.w / 2.0, pad.y - pad.h / 2.0, pad.x + pad.w / 2.0, pad.y + pad.h / 2.0)
    return seg_box_dist(ax, ay, bx, by, pbox)


def point_in_pad(px: float, py: float, pad: PadGeom, margin: float = 0.0) -> bool:
    return pad_point_dist(px, py, pad) <= margin + EPS


def parse_keepout(spec: str) -> tuple[str, tuple[float, float, float, float]]:
    if ":" not in spec:
        raise argparse.ArgumentTypeError(f"Keepout must be name:x0,y0,x1,y1 (got {spec!r})")
    name, coords_s = spec.split(":", 1)
    parts = [float(p.strip()) for p in coords_s.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError(f"Keepout needs 4 numbers x0,y0,x1,y1 (got {spec!r})")
    x0, y0, x1, y1 = parts
    return name.strip(), (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


def extract_artwork_points(artwork_item: dict[str, Any]) -> list[tuple[float, float]]:
    """Extract footprint-local points (mm) from an artwork graphic for bounding boxes."""
    graphic = artwork_item.get("graphic") or {}
    geom = graphic.get("geometry") or {}
    gtype = geom.get("type")
    pts: list[tuple[float, float]] = []
    if gtype == "line":
        for key in ("from", "to"):
            pt = geom.get(key)
            if pt:
                pts.append((nm_to_mm(pt["x_nm"]), nm_to_mm(pt["y_nm"])))
    elif gtype in ("polyline", "polygon"):
        for pt in geom.get("points", []):
            pts.append((nm_to_mm(pt["x_nm"]), nm_to_mm(pt["y_nm"])))
    elif gtype == "rectangle":
        for key in ("min", "max", "from", "to"):
            pt = geom.get(key)
            if pt:
                pts.append((nm_to_mm(pt["x_nm"]), nm_to_mm(pt["y_nm"])))
        if "center" in geom and "width_nm" in geom and "height_nm" in geom:
            cx, cy = nm_to_mm(geom["center"]["x_nm"]), nm_to_mm(geom["center"]["y_nm"])
            hw, hh = nm_to_mm(geom["width_nm"]) / 2.0, nm_to_mm(geom["height_nm"]) / 2.0
            pts.extend([(cx - hw, cy - hh), (cx + hw, cy + hh)])
    elif gtype == "circle":
        center = geom.get("center")
        r = nm_to_mm(geom.get("radius_nm", 0))
        if center:
            cx, cy = nm_to_mm(center["x_nm"]), nm_to_mm(center["y_nm"])
            pts.extend([(cx - r, cy - r), (cx + r, cy + r)])
    elif gtype == "arc":
        for key in ("start", "end", "mid", "center"):
            pt = geom.get(key)
            if pt:
                pts.append((nm_to_mm(pt["x_nm"]), nm_to_mm(pt["y_nm"])))
    return pts


def select_board(project: dict[str, Any], board_id: str | None) -> tuple[dict[str, Any], dict[str, Any]]:
    boards = project.get("boards") or []
    if not boards:
        raise RuntimeError("Project has no boards.")
    if board_id:
        for b in boards:
            if b["id"] == board_id:
                board_summary = b
                break
        else:
            raise RuntimeError(f"Board UUID {board_id!r} not found.")
    else:
        board_summary = boards[0]
    board_detail = project.get("board") or {}
    if board_detail.get("id") != board_summary["id"]:
        # Multi-board fallback: merge available fields from summary
        board_detail = {**board_detail, **board_summary}
    return board_summary, board_detail


def assign_track_nets(
    raw_tracks: list[dict[str, Any]],
    vias: list[ViaGeom],
    pads: list[PadGeom],
    layer_names: dict[str, str],
) -> list[TrackSeg]:
    """Infer each track's logical net via geometric copper connectivity from pads and vias."""
    n = len(raw_tracks)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    segs_meta: list[tuple[str, float, float, float, float, float]] = []
    # Spatial endpoint bucketing (0.05 mm grid) for fast junction merging
    endpoint_buckets: dict[tuple[str, int, int], list[int]] = defaultdict(list)
    for idx, t in enumerate(raw_tracks):
        lid = t["layer"]
        ax, ay = nm_to_mm(t["start"]["x_nm"]), nm_to_mm(t["start"]["y_nm"])
        bx, by = nm_to_mm(t["end"]["x_nm"]), nm_to_mm(t["end"]["y_nm"])
        w = nm_to_mm(t["width_nm"])
        segs_meta.append((lid, ax, ay, bx, by, w))
        for x, y in ((ax, ay), (bx, by)):
            gx, gy = int(round(x * 20)), int(round(y * 20))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for other in endpoint_buckets.get((lid, gx + dx, gy + dy), ()):
                        _, oax, oay, obx, oby, ow = segs_meta[other]
                        tol = max(w, ow) * 0.55 + 0.01
                        if (
                            math.hypot(x - oax, y - oay) <= tol
                            or math.hypot(x - obx, y - oby) <= tol
                        ):
                            union(idx, other)
            endpoint_buckets[(lid, gx, gy)].append(idx)

    # Also merge tracks bridged by vias (across any layers)
    via_buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
    for v_idx, v in enumerate(vias):
        via_buckets[(int(round(v.x * 2)), int(round(v.y * 2)))].append(v_idx)

    via_tracks: dict[int, list[int]] = defaultdict(list)
    root_nets: dict[int, set[str]] = defaultdict(set)

    # Seed from vias
    for idx, (_lid, ax, ay, bx, by, w) in enumerate(segs_meta):
        min_gx, max_gx = int(math.floor(min(ax, bx) * 2)) - 1, int(math.ceil(max(ax, bx) * 2)) + 1
        min_gy, max_gy = int(math.floor(min(ay, by) * 2)) - 1, int(math.ceil(max(ay, by) * 2)) + 1
        for gx in range(min_gx, max_gx + 1):
            for gy in range(min_gy, max_gy + 1):
                for v_idx in via_buckets.get((gx, gy), ()):
                    v = vias[v_idx]
                    if point_seg_dist(v.x, v.y, ax, ay, bx, by) <= (v.diameter + w) / 2.0 + 0.01:
                        via_tracks[v_idx].append(idx)
                        if v.net:
                            root_nets[find(idx)].add(v.net)

    for idxs in via_tracks.values():
        for other in idxs[1:]:
            union(idxs[0], other)

    # Seed from pads
    pad_buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
    for p_idx, p in enumerate(pads):
        min_gx = int(math.floor((p.x - p.w / 2.0) * 2)) - 1
        max_gx = int(math.ceil((p.x + p.w / 2.0) * 2)) + 1
        min_gy = int(math.floor((p.y - p.h / 2.0) * 2)) - 1
        max_gy = int(math.ceil((p.y + p.h / 2.0) * 2)) + 1
        for gx in range(min_gx, max_gx + 1):
            for gy in range(min_gy, max_gy + 1):
                pad_buckets[(gx, gy)].append(p_idx)

    pad_tracks: dict[int, list[int]] = defaultdict(list)
    for idx, (lid, ax, ay, bx, by, w) in enumerate(segs_meta):
        min_gx, max_gx = int(math.floor(min(ax, bx) * 2)) - 1, int(math.ceil(max(ax, bx) * 2)) + 1
        min_gy, max_gy = int(math.floor(min(ay, by) * 2)) - 1, int(math.ceil(max(ay, by) * 2)) + 1
        seen_pads: set[int] = set()
        for gx in range(min_gx, max_gx + 1):
            for gy in range(min_gy, max_gy + 1):
                for p_idx in pad_buckets.get((gx, gy), ()):
                    if p_idx in seen_pads:
                        continue
                    seen_pads.add(p_idx)
                    p = pads[p_idx]
                    if lid not in p.layers:
                        continue
                    if pad_seg_dist(ax, ay, bx, by, p) <= w / 2.0 + 0.005:
                        pad_tracks[p_idx].append(idx)
                        if p.net:
                            root_nets[find(idx)].add(p.net)

    for idxs in pad_tracks.values():
        for other in idxs[1:]:
            union(idxs[0], other)

    # Propagate seeded nets across merged components
    merged_nets: dict[int, set[str]] = defaultdict(set)
    for old_root, names in root_nets.items():
        merged_nets[find(old_root)].update(names)

    result: list[TrackSeg] = []
    for idx, t in enumerate(raw_tracks):
        lid, ax, ay, bx, by, w = segs_meta[idx]
        nets = merged_nets.get(find(idx), set())
        net_name = sorted(nets)[0] if len(nets) == 1 else ("/".join(sorted(nets)) if nets else None)
        result.append(
            TrackSeg(
                id=t["id"],
                layer_id=lid,
                layer_name=layer_names.get(lid, lid),
                ax=ax,
                ay=ay,
                bx=bx,
                by=by,
                width=w,
                net=net_name,
            )
        )
    return result


def connected_layer_runs(segs: list[TrackSeg]) -> list[tuple[str | None, float, int]]:
    """Group touching segments on the same layer and return (net, total_length_mm, seg_count)."""
    n = len(segs)
    if n == 0:
        return []
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i, s in enumerate(segs):
        for x, y in ((s.ax, s.ay), (s.bx, s.by)):
            gx, gy = int(round(x * 10)), int(round(y * 10))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for j in buckets.get((gx + dx, gy + dy), ()):
                        o = segs[j]
                        if s.net != o.net:
                            continue
                        tol = max(s.width, o.width) * 0.6 + 0.02
                        if (
                            math.hypot(x - o.ax, y - o.ay) <= tol
                            or math.hypot(x - o.bx, y - o.by) <= tol
                        ):
                            union(i, j)
            buckets[(gx, gy)].append(i)

    groups: dict[int, list[TrackSeg]] = defaultdict(list)
    for i, s in enumerate(segs):
        groups[find(i)].append(s)

    runs = [
        (grp[0].net, sum(s.length for s in grp), len(grp))
        for grp in groups.values()
    ]
    runs.sort(key=lambda item: item[1], reverse=True)
    return runs


def run_audit(args: argparse.Namespace) -> dict[str, Any]:
    if args.connect:
        cmd = ["pcbcraft-cli", "mcp", "--connect", str(args.connect)]
        if args.token_file:
            cmd.extend(["--token-file", args.token_file])
    elif args.connection_file:
        cmd = ["pcbcraft-cli", "mcp", "--connection-file", args.connection_file]
    else:
        if not args.project:
            raise SystemExit("Provide --project PATH, --connection-file FILE, or --connect PORT.")
        cmd = ["pcbcraft-cli", "mcp"]
        # pcb.refill_zones requires a writable in-memory session (never touches disk headless)
        if not args.drc:
            cmd.append("--read-only")
        cmd.extend(["--project", args.project])

    mcp = MCPClient(cmd)
    try:
        inspected = mcp.call("inspect_project", {})
        project = inspected["project"]
        board_summary, board_detail = select_board(project, args.board)
        board_id = board_summary["id"]

        # 1. Layers and stackup
        layers = board_summary.get("layers") or []
        layer_names = {lyr["id"]: lyr["name"] for lyr in layers}
        copper_layers = [lyr for lyr in layers if lyr.get("purpose") == "copper"]
        front_copper_ids = {lyr["id"] for lyr in copper_layers if lyr.get("side") == "front"}
        back_copper_ids = {lyr["id"] for lyr in copper_layers if lyr.get("side") == "back"}
        outline_layer_ids = {lyr["id"] for lyr in layers if lyr.get("purpose") == "outline"}

        setup = board_detail.get("setup") or {}
        stackup = setup.get("stackup") or {}
        strata = stackup.get("strata") or []
        finished_nm = stackup.get("finished_thickness_nm")
        missing_strata = [
            {"index": i, "kind": s.get("kind"), "layer": layer_names.get(s.get("layer", ""), s.get("layer"))}
            for i, s in enumerate(strata)
            if s.get("thickness_nm") is None
        ]
        stackup_ok = finished_nm is not None and len(strata) > 0 and len(missing_strata) == 0

        # 2. Components, definitions, netlist -> Pads, footprints, holes
        comp_by_id = {c["id"]: c for c in project.get("components") or []}
        defs_by_key = {
            (d["library"], d["id"], d["revision"]): d
            for d in board_detail.get("definitions") or []
        }
        term_to_net: dict[tuple[str, str], str] = {}
        for net_entry in (board_detail.get("netlist") or {}).get("nets") or []:
            nname = net_entry["name"]
            for term in net_entry.get("terminals") or []:
                # 0.3.0 gives board terminals a component number; 0.1.1 gave a symbol ID.
                owner = f"component-{term['component']}" if "component" in term else term["symbol"]
                term_to_net[(owner, term["terminal"])] = nname

        pads: list[PadGeom] = []
        footprint_boxes: dict[str, tuple[float, float, float, float]] = {}
        mounting_holes: list[tuple[str, float, float, float]] = []

        for fp in board_detail.get("footprints") or []:
            comp = comp_by_id.get(fp.get("component"), {})
            ref = comp.get("reference") or (fp.get("reference_appearance") or {}).get("text") or fp["id"]
            ox, oy = nm_to_mm(fp["x_nm"]), nm_to_mm(fp["y_nm"])
            rot = float(fp.get("rotation", 0))
            side = fp.get("side", "front")
            dkey = (fp.get("library"), fp.get("definition"), fp.get("definition_revision"))
            fdef = defs_by_key.get(dkey) or {}
            def_pads_by_num = {str(p["number"]): p for p in fdef.get("pads") or []}

            xs: list[float] = []
            ys: list[float] = []

            # Pin/pad geometries
            pin_by_padnum = {str(p["pad"]["pad"]): p for p in fp.get("pins") or []}
            for pnum, dpad in def_pads_by_num.items():
                pin = pin_by_padnum.get(pnum)
                if pin:
                    px, py = nm_to_mm(pin["x_nm"]), nm_to_mm(pin["y_nm"])
                    term = pin.get("terminal") or {}
                    pnet = term_to_net.get((fp.get("component"), term.get("terminal", ""))) or term_to_net.get(
                        (term.get("symbol", ""), term.get("terminal", ""))
                    )
                    clayers = tuple((pin.get("copper_layers") or {}).get("layers") or ())
                else:
                    px, py = transform_local_point(
                        nm_to_mm(dpad["center"]["x_nm"]),
                        nm_to_mm(dpad["center"]["y_nm"]),
                        ox,
                        oy,
                        rot,
                        side,
                    )
                    pnet = None
                    clayers = tuple(front_copper_ids if side == "front" else back_copper_ids)

                pw = nm_to_mm(dpad.get("width_nm", 0))
                ph = nm_to_mm(dpad.get("height_nm", 0))
                total_rot = (rot + float(dpad.get("rotation", 0))) % 180.0
                if abs(total_rot - 90.0) < 45.0:
                    pw, ph = ph, pw
                is_smd = dpad.get("copper") == "component_side" and "drill_nm" not in dpad
                pshape = str(dpad.get("shape", "rectangle"))
                pads.append(PadGeom(ref, pnum, pnet, px, py, pw, ph, pshape, is_smd, clayers))
                xs.extend([px - pw / 2.0, px + pw / 2.0])
                ys.extend([py - ph / 2.0, py + ph / 2.0])

            # Body bounds from courtyard/fabrication/silkscreen artwork
            art_xs: list[float] = []
            art_ys: list[float] = []
            for purpose_pref in ("courtyard", "fabrication", "silkscreen"):
                pts_found = []
                for art in fdef.get("artwork") or []:
                    if art.get("purpose") == purpose_pref:
                        pts_found.extend(extract_artwork_points(art))
                if pts_found:
                    for lx, ly in pts_found:
                        wx, wy = transform_local_point(lx, ly, ox, oy, rot, side)
                        art_xs.append(wx)
                        art_ys.append(wy)
                    break

            bx_list = art_xs or xs
            by_list = art_ys or ys
            if bx_list and by_list:
                footprint_boxes[ref] = (min(bx_list), min(by_list), max(bx_list), max(by_list))

            # Non-plated holes (mounting holes & locating pegs)
            for h_idx, hole in enumerate(fp.get("non_plated_holes") or [], start=1):
                hx = nm_to_mm(hole["center"]["x_nm"])
                hy = nm_to_mm(hole["center"]["y_nm"])
                hd = nm_to_mm(hole["diameter_nm"])
                if hd >= args.min_mounting_hole_mm or ref.upper().startswith("H"):
                    mounting_holes.append((f"{ref}.NPTH{h_idx}", hx, hy, hd))
            # Plated mounting hole footprints (e.g. H1-H4 with single large drill)
            if ref.upper().startswith("H"):
                for dpad in fdef.get("pads") or []:
                    if dpad.get("drill_nm", 0) >= args.min_mounting_hole_mm * NM_PER_MM:
                        hx, hy = transform_local_point(
                            nm_to_mm(dpad["center"]["x_nm"]),
                            nm_to_mm(dpad["center"]["y_nm"]),
                            ox,
                            oy,
                            rot,
                            side,
                        )
                        mounting_holes.append((f"{ref}.{dpad['number']}", hx, hy, nm_to_mm(dpad["drill_nm"])))

        # 3. Board outline segments & bounding box
        outline_edges: list[tuple[float, float, float, float]] = []
        oxs: list[float] = []
        oys: list[float] = []
        for drw in board_summary.get("drawings") or []:
            if drw.get("layer") not in outline_layer_ids:
                continue
            pts = [(nm_to_mm(p["x_nm"]), nm_to_mm(p["y_nm"])) for p in drw.get("points") or []]
            for x, y in pts:
                oxs.append(x)
                oys.append(y)
            if len(pts) >= 2:
                pairs = list(zip(pts, pts[1:]))
                if drw.get("closed") and len(pts) >= 3:
                    pairs.append((pts[-1], pts[0]))
                for (ax, ay), (bx, by) in pairs:
                    outline_edges.append((ax, ay, bx, by))
        board_bounds = (min(oxs), min(oys), max(oxs), max(oys)) if oxs and oys else None

        # 4. Vias and tracks with inferred net ownership
        vias = [
            ViaGeom(
                id=v["id"],
                x=nm_to_mm(v["at"]["x_nm"]),
                y=nm_to_mm(v["at"]["y_nm"]),
                diameter=nm_to_mm(v["diameter_nm"]),
                drill=nm_to_mm(v["drill_nm"]),
                net=v.get("net"),
            )
            for v in board_summary.get("vias") or []
        ]
        tracks = assign_track_nets(board_summary.get("tracks") or [], vias, pads, layer_names)

        # 5. Layer lengths, bottom-layer runs, and short segments
        len_by_layer: dict[str, float] = defaultdict(float)
        seg_count_by_layer: dict[str, int] = defaultdict(int)
        short_segs: list[dict[str, Any]] = []
        min_track_width = min((t.width for t in tracks), default=None)

        for t in tracks:
            tlen = t.length
            len_by_layer[t.layer_name] += tlen
            seg_count_by_layer[t.layer_name] += 1
            if tlen < args.short_segment_mm - EPS:
                short_segs.append(
                    {
                        "id": t.id,
                        "layer": t.layer_name,
                        "net": t.net,
                        "length_mm": round(tlen, 5),
                        "at": [round(t.ax, 3), round(t.ay, 3)],
                    }
                )

        total_len = sum(len_by_layer.values())
        back_len = sum(t.length for t in tracks if t.layer_id in back_copper_ids)
        back_pct = (100.0 * back_len / total_len) if total_len > 0 else 0.0

        back_non_gnd = [
            t for t in tracks if t.layer_id in back_copper_ids and t.net != args.ground_net
        ]
        long_back_runs = [
            {"net": net, "length_mm": round(length, 2), "segments": cnt}
            for net, length, cnt in connected_layer_runs(back_non_gnd)
            if length > args.long_bcu_run_mm
        ]

        # 6. Cross-layer ground-plane crossings (Top non-GND over Bottom non-GND)
        top_non_gnd = [
            t for t in tracks if t.layer_id in front_copper_ids and t.net != args.ground_net
        ]
        cross_layer_pairs: dict[tuple[str, str], int] = defaultdict(int)
        for ts in top_non_gnd:
            for bs in back_non_gnd:
                if ts.net == bs.net and ts.net is not None:
                    continue
                if segments_intersect(ts.ax, ts.ay, ts.bx, ts.by, bs.ax, bs.ay, bs.bx, bs.by):
                    cross_layer_pairs[(ts.net or "<unknown>", bs.net or "<unknown>")] += 1
        cross_layer_list = [
            {"top_net": k[0], "bottom_net": k[1], "crossings": v}
            for k, v in sorted(cross_layer_pairs.items(), key=lambda kv: (-kv[1], kv[0]))
        ]

        # 7. Via-row slot detection (clusters of >= 3 non-GND vias chained <= 1.2 mm apart)
        non_gnd_vias = [v for v in vias if v.net != args.ground_net]
        gnd_vias = [v for v in vias if v.net == args.ground_net]
        via_adj: dict[int, list[int]] = defaultdict(list)
        for i in range(len(non_gnd_vias)):
            for j in range(i + 1, len(non_gnd_vias)):
                d = math.hypot(
                    non_gnd_vias[i].x - non_gnd_vias[j].x,
                    non_gnd_vias[i].y - non_gnd_vias[j].y,
                )
                if d <= args.via_slot_pitch_mm:
                    via_adj[i].append(j)
                    via_adj[j].append(i)
        visited: set[int] = set()
        via_row_slots: list[dict[str, Any]] = []
        for i in range(len(non_gnd_vias)):
            if i in visited or not via_adj[i]:
                continue
            comp_idxs: list[int] = []
            stack = [i]
            while stack:
                cur = stack.pop()
                if cur in visited:
                    continue
                visited.add(cur)
                comp_idxs.append(cur)
                stack.extend(via_adj[cur])
            if len(comp_idxs) >= 3:
                pts = [(non_gnd_vias[k].x, non_gnd_vias[k].y) for k in comp_idxs]
                span = max(
                    math.hypot(ax - bx, ay - by) for ax, ay in pts for bx, by in pts
                )
                via_row_slots.append(
                    {
                        "via_count": len(comp_idxs),
                        "span_mm": round(span, 2),
                        "nets": sorted({non_gnd_vias[k].net or "<unknown>" for k in comp_idxs}),
                    }
                )

        # 8. Return-via proximity (non-GND via to nearest GND via, center-to-center)
        return_via_dists: list[tuple[float, ViaGeom]] = []
        for v in non_gnd_vias:
            if not gnd_vias:
                return_via_dists.append((float("inf"), v))
            else:
                nearest = min(math.hypot(v.x - g.x, v.y - g.y) for g in gnd_vias)
                return_via_dists.append((nearest, v))
        return_via_dists.sort(key=lambda item: item[0], reverse=True)
        within_1mm = sum(1 for d, _ in return_via_dists if d <= 1.0 + EPS)
        within_1_6mm = sum(1 for d, _ in return_via_dists if d <= 1.6 + EPS)
        within_2_5mm = sum(1 for d, _ in return_via_dists if d <= 2.5 + EPS)

        # 9. Unexpected vias in SMD pads
        allow_pad_vias = list(args.allow_pad_via or [])
        smd_pads = [p for p in pads if p.is_smd]
        ep_pad_vias: list[dict[str, Any]] = []
        unexpected_smd_vias: list[dict[str, Any]] = []
        for v in vias:
            vr = v.diameter / 2.0
            for p in smd_pads:
                if point_in_pad(v.x, v.y, p, margin=vr - EPS):
                    tag = f"{p.ref}.{p.pad}"
                    entry = {
                        "via_net": v.net,
                        "pad": tag,
                        "pad_net": p.net,
                        "pad_area_mm2": round(p.area, 2),
                        "at": [round(v.x, 3), round(v.y, 3)],
                    }
                    if any(fnmatch.fnmatch(tag, pat) for pat in allow_pad_vias) or (
                        p.area >= args.ep_area_mm2 and p.net == args.ground_net and v.net == args.ground_net
                    ):
                        ep_pad_vias.append(entry)
                    else:
                        unexpected_smd_vias.append(entry)

        # 10. Copper-to-edge clearance, custom keepouts, and mounting-hole keepouts
        min_edge_clearance: float | None = None
        if outline_edges:
            edge_dists: list[float] = []
            for t in tracks:
                d = min(
                    seg_seg_dist(t.ax, t.ay, t.bx, t.by, *e) - t.width / 2.0
                    for e in outline_edges
                )
                edge_dists.append(d)
            for v in vias:
                d = min(
                    point_seg_dist(v.x, v.y, *e) - v.diameter / 2.0
                    for e in outline_edges
                )
                edge_dists.append(d)
            if edge_dists:
                min_edge_clearance = min(edge_dists)

        keepout_results: list[dict[str, Any]] = []
        for kname, kbox in args.keepouts or []:
            t_hits = sum(
                1
                for t in tracks
                if seg_box_dist(t.ax, t.ay, t.bx, t.by, kbox) - t.width / 2.0 < -EPS
            )
            v_hits = sum(
                1 for v in vias if point_box_dist(v.x, v.y, kbox) - v.diameter / 2.0 < -EPS
            )
            keepout_results.append(
                {
                    "name": kname,
                    "box_mm": list(kbox),
                    "track_intrusions": t_hits,
                    "via_intrusions": v_hits,
                }
            )

        hole_keepout_results: list[dict[str, Any]] = []
        for hname, hx, hy, hd in mounting_holes:
            r_ko = max(args.hole_keepout_mm, hd / 2.0 + 0.5)
            t_hits = sum(
                1
                for t in tracks
                if point_seg_dist(hx, hy, t.ax, t.ay, t.bx, t.by) - t.width / 2.0 < r_ko - EPS
            )
            v_hits = sum(
                1
                for v in vias
                if math.hypot(v.x - hx, v.y - hy) - v.diameter / 2.0 < r_ko - EPS
            )
            hole_keepout_results.append(
                {
                    "hole": hname,
                    "at": [round(hx, 2), round(hy, 2)],
                    "drill_mm": round(hd, 2),
                    "keepout_r_mm": round(r_ko, 2),
                    "track_intrusions": t_hits,
                    "via_intrusions": v_hits,
                }
            )

        # 11. Component-to-edge (< 2.5 mm) & connector body gaps
        edge_near_parts: list[dict[str, Any]] = []
        if board_bounds:
            bx0, by0, bx1, by1 = board_bounds
            for ref, (x0, y0, x1, y1) in sorted(footprint_boxes.items()):
                margin = min(x0 - bx0, bx1 - x1, y0 - by0, by1 - y1)
                if margin < args.edge_component_mm - EPS:
                    edge_near_parts.append({"ref": ref, "edge_margin_mm": round(margin, 2)})
            edge_near_parts.sort(key=lambda item: item["edge_margin_mm"])

        conn_refs = sorted(r for r in footprint_boxes if r.upper().startswith("J"))
        tight_conn_gaps: list[dict[str, Any]] = []
        for i, a in enumerate(conn_refs):
            for b in conn_refs[i + 1 :]:
                gap = box_box_dist(footprint_boxes[a], footprint_boxes[b])
                if gap < args.connector_gap_mm + 2.0:
                    tight_conn_gaps.append({"pair": f"{a}<->{b}", "gap_mm": round(gap, 2)})
        tight_conn_gaps.sort(key=lambda item: item["gap_mm"])

        # 12. Decoupling capacitor proximity
        power_nets = set(args.power_nets or [])
        if not power_nets:
            # Heuristic: common power net naming patterns
            all_nets = {p.net for p in pads if p.net}
            power_nets = {
                n
                for n in all_nets
                if n != args.ground_net
                and (
                    n.startswith(("+", "V", "PWR"))
                    or any(tok in n.upper() for tok in ("VDD", "VCC", "VBUS", "3V3", "5V", "AVDD", "DVDD"))
                )
            }
        ic_power_pads: dict[str, list[PadGeom]] = defaultdict(list)
        for p in pads:
            if p.ref.upper().startswith("U") and p.net in power_nets:
                ic_power_pads[p.net].append(p)

        pads_by_ref: dict[str, list[PadGeom]] = defaultdict(list)
        for p in pads:
            pads_by_ref[p.ref].append(p)

        decoupling_report: list[dict[str, Any]] = []
        for ref, rpads in sorted(pads_by_ref.items()):
            if not ref.upper().startswith("C") or len(rpads) != 2:
                continue
            nets = {p.net for p in rpads}
            if args.ground_net not in nets:
                continue
            p_other = next((p for p in rpads if p.net != args.ground_net), None)
            p_gnd = next((p for p in rpads if p.net == args.ground_net), None)
            if not p_other or not p_gnd or p_other.net not in ic_power_pads:
                continue
            nearest_ic = min(
                ic_power_pads[p_other.net],
                key=lambda ip: math.hypot(p_other.x - ip.x, p_other.y - ip.y),
            )
            ic_dist = math.hypot(p_other.x - nearest_ic.x, p_other.y - nearest_ic.y)
            gnd_via_dist = (
                min(math.hypot(p_gnd.x - gv.x, p_gnd.y - gv.y) for gv in gnd_vias)
                if gnd_vias
                else float("inf")
            )
            decoupling_report.append(
                {
                    "cap": ref,
                    "net": p_other.net,
                    "nearest_ic_pin": f"{nearest_ic.ref}.{nearest_ic.pad}",
                    "ic_dist_mm": round(ic_dist, 2),
                    "gnd_via_dist_mm": round(gnd_via_dist, 2) if math.isfinite(gnd_via_dist) else None,
                }
            )
        decoupling_report.sort(key=lambda item: item["ic_dist_mm"], reverse=True)

        # 13. Optional PCBCraft automated checks
        assembly_check = None
        if args.assembly:
            assembly_check = mcp.call(
                "execute",
                {"command": "pcb.check_assembly", "params": {"board": board_id}, "inspect": False},
            ).get("assembly_check")

        drc_result = None
        refill_error = None
        if args.drc:
            if board_summary.get("zones"):
                try:
                    mcp.call(
                        "execute",
                        {"command": "pcb.refill_zones", "params": {"board": board_id}, "inspect": False},
                    )
                except RuntimeError as exc:
                    refill_error = str(exc)
            drc_result = mcp.call(
                "execute",
                {"command": "pcb.check_design", "params": {"board": board_id}, "inspect": False},
            ).get("design_check")

        return {
            "project": project.get("name"),
            "board_id": board_id,
            "board_name": board_summary.get("name"),
            "board_bounds_mm": [round(v, 2) for v in board_bounds] if board_bounds else None,
            "counts": {
                "components": len(project.get("components") or []),
                "footprints": len(board_detail.get("footprints") or []),
                "nets": len((board_detail.get("netlist") or {}).get("nets") or []),
                "copper_layers": len(copper_layers),
                "tracks": len(tracks),
                "vias": len(vias),
                "gnd_vias": len(gnd_vias),
                "non_gnd_vias": len(non_gnd_vias),
                "zones": len(board_summary.get("zones") or []),
            },
            "stackup": {
                "complete_for_power_analysis": stackup_ok,
                "finished_thickness_mm": round(nm_to_mm(finished_nm), 3) if finished_nm is not None else None,
                "missing_thickness_strata": missing_strata,
            },
            "routing": {
                "total_length_mm": round(total_len, 2),
                "length_by_layer_mm": {k: round(v, 2) for k, v in sorted(len_by_layer.items())},
                "segments_by_layer": dict(sorted(seg_count_by_layer.items())),
                "bottom_share_pct": round(back_pct, 2),
                "min_track_width_mm": round(min_track_width, 4) if min_track_width is not None else None,
                "long_bottom_runs_over_mm": args.long_bcu_run_mm,
                "long_bottom_runs": long_back_runs,
                "short_segments_under_mm": args.short_segment_mm,
                "short_segments_count": len(short_segs),
                "short_segments_sample": short_segs[:10],
            },
            "ground_integrity": {
                "cross_layer_non_gnd_crossings_total": sum(item["crossings"] for item in cross_layer_list),
                "cross_layer_net_pairs_count": len(cross_layer_list),
                "cross_layer_pairs": cross_layer_list[:20],
                "via_row_slots": via_row_slots,
                "return_via_proximity": {
                    "non_gnd_vias": len(non_gnd_vias),
                    "within_1_0mm": within_1mm,
                    "within_1_6mm": within_1_6mm,
                    "within_2_5mm": within_2_5mm,
                    "worst": [
                        {
                            "net": v.net,
                            "dist_mm": round(d, 2) if math.isfinite(d) else None,
                            "at": [round(v.x, 2), round(v.y, 2)],
                        }
                        for d, v in return_via_dists[:10]
                    ],
                },
            },
            "dfm_and_keepouts": {
                "min_copper_edge_clearance_mm": round(min_edge_clearance, 4)
                if min_edge_clearance is not None
                else None,
                "allowed_or_ep_smd_vias": len(ep_pad_vias),
                "unexpected_smd_pad_vias_count": len(unexpected_smd_vias),
                "unexpected_smd_pad_vias": unexpected_smd_vias[:15],
                "custom_keepouts": keepout_results,
                "mounting_hole_keepouts": hole_keepout_results,
                "parts_within_edge_margin": edge_near_parts,
                "tight_connector_gaps": tight_conn_gaps,
            },
            "decoupling_proximity_worst": decoupling_report[:15],
            "pcbcraft_checks": {
                "refill_error": refill_error,
                "design_check": (
                    {
                        "total": drc_result["total"],
                        "counts": drc_result["counts"],
                        "violations_sample": drc_result["violations"][:20],
                    }
                    if drc_result is not None
                    else None
                ),
                "assembly_check": (
                    {
                        "findings_count": len(assembly_check.get("findings") or []),
                        "findings": assembly_check.get("findings") or [],
                    }
                    if assembly_check is not None
                    else None
                ),
            },
        }
    finally:
        mcp.close()


def print_summary(report: dict[str, Any]) -> None:
    c = report["counts"]
    st = report["stackup"]
    rt = report["routing"]
    gi = report["ground_integrity"]
    dfm = report["dfm_and_keepouts"]
    pc = report["pcbcraft_checks"]

    print(f"=== PCBCraft Board Audit: {report['project']} ({report['board_name']}) ===")
    if report["board_bounds_mm"]:
        x0, y0, x1, y1 = report["board_bounds_mm"]
        print(f"Outline: {x1 - x0:.2f} x {y1 - y0:.2f} mm  bounds={report['board_bounds_mm']}")
    print(
        f"Counts: {c['components']} components, {c['footprints']} footprints, {c['nets']} nets, "
        f"{c['copper_layers']} copper layers, {c['tracks']} tracks, "
        f"{c['vias']} vias ({c['gnd_vias']} GND / {c['non_gnd_vias']} signal), {c['zones']} zones"
    )

    stack_status = "OK" if st["complete_for_power_analysis"] else "INCOMPLETE (power analysis will return unknown)"
    print(f"\n[Stackup] {stack_status} | finished={st['finished_thickness_mm']} mm")
    if st["missing_thickness_strata"]:
        print(f"  Missing thickness strata: {st['missing_thickness_strata']}")

    print(
        f"\n[Routing] total={rt['total_length_mm']} mm | layers={rt['length_by_layer_mm']} | "
        f"bottom={rt['bottom_share_pct']}% | min_width={rt['min_track_width_mm']} mm"
    )
    print(
        f"  Short segments (<{rt['short_segments_under_mm']} mm): {rt['short_segments_count']}"
        + ("  <-- FIX BEFORE ZONE FILL" if rt["short_segments_count"] else "")
    )
    if rt["long_bottom_runs"]:
        top_runs = ", ".join(
            f"{r['net'] or '<unknown>'}={r['length_mm']}mm" for r in rt["long_bottom_runs"][:8]
        )
        print(
            f"  Bottom non-GND runs >{rt['long_bottom_runs_over_mm']} mm: "
            f"{len(rt['long_bottom_runs'])} ({top_runs})"
        )

    rv = gi["return_via_proximity"]
    print(
        f"\n[Ground Integrity] cross-layer Top/Bottom non-GND crossings="
        f"{gi['cross_layer_non_gnd_crossings_total']} across {gi['cross_layer_net_pairs_count']} net pairs"
    )
    for pair in gi["cross_layer_pairs"][:8]:
        print(f"  Top {pair['top_net']} x Bottom {pair['bottom_net']}: {pair['crossings']}")
    if gi["via_row_slots"]:
        print(f"  Via-row slot clusters (>=3 non-GND vias): {gi['via_row_slots']}")
    print(
        f"  Return-via proximity ({rv['non_gnd_vias']} non-GND vias): "
        f"<=1.0mm: {rv['within_1_0mm']}, <=1.6mm: {rv['within_1_6mm']}, <=2.5mm: {rv['within_2_5mm']}"
    )
    if rv["worst"]:
        worst_s = ", ".join(f"{w['net']}={w['dist_mm']}mm" for w in rv["worst"][:5])
        print(f"  Worst return-via distances: {worst_s}")

    print(
        f"\n[DFM & Keepouts] min copper-to-edge={dfm['min_copper_edge_clearance_mm']} mm | "
        f"EP/allowed SMD vias={dfm['allowed_or_ep_smd_vias']} | "
        f"unexpected SMD pad vias={dfm['unexpected_smd_pad_vias_count']}"
    )
    for item in dfm["unexpected_smd_pad_vias"][:8]:
        print(f"  UNEXPECTED SMD VIA: net={item['via_net']} in {item['pad']} ({item['pad_net']}) at {item['at']}")
    for ko in dfm["custom_keepouts"]:
        print(
            f"  Keepout {ko['name']}: tracks={ko['track_intrusions']}, vias={ko['via_intrusions']}"
        )
    for hk in dfm["mounting_hole_keepouts"]:
        print(
            f"  Hole {hk['hole']} (r={hk['keepout_r_mm']} mm): "
            f"tracks={hk['track_intrusions']}, vias={hk['via_intrusions']}"
        )
    if dfm["parts_within_edge_margin"]:
        near_s = ", ".join(
            f"{p['ref']}({p['edge_margin_mm']}mm)" for p in dfm["parts_within_edge_margin"][:10]
        )
        print(f"  Parts <2.5 mm from edge ({len(dfm['parts_within_edge_margin'])}): {near_s}")
    if dfm["tight_connector_gaps"]:
        gaps_s = ", ".join(f"{g['pair']}={g['gap_mm']}mm" for g in dfm["tight_connector_gaps"][:8])
        print(f"  Tight connector body gaps: {gaps_s}")

    if report["decoupling_proximity_worst"]:
        print("\n[Decoupling Cap Proximity (farthest first)]")
        for cap in report["decoupling_proximity_worst"][:8]:
            print(
                f"  {cap['cap']} ({cap['net']}) -> {cap['nearest_ic_pin']}: "
                f"{cap['ic_dist_mm']} mm | GND via: {cap['gnd_via_dist_mm']} mm"
            )

    if pc["refill_error"]:
        print(f"\n[PCBCraft Zone Refill] ERROR: {pc['refill_error']}")
    if pc["design_check"] is not None:
        dc = pc["design_check"]
        print(f"\n[PCBCraft DRC] total={dc['total']} counts={dc['counts']}")
        for v in dc["violations_sample"][:10]:
            print(f"  {v.get('kind')}: {v.get('message', '')[:140]}")
    if pc["assembly_check"] is not None:
        ac = pc["assembly_check"]
        print(f"\n[PCBCraft Assembly Check] findings={ac['findings_count']}")
        for f in ac["findings"][:10]:
            print(f"  {f.get('check_kind')}: {f.get('message', '')[:140]}")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Audit any PCBCraft board via pcbcraft-cli MCP.")
    target = ap.add_mutually_exclusive_group(required=True)
    target.add_argument("--project", help="Path to PCBCraft project folder or .pc archive.")
    target.add_argument("--connection-file", help="Live desktop MCP connection file.")
    target.add_argument("--connect", help="Live desktop MCP loopback port.")
    ap.add_argument("--token-file", help="Token file when using --connect.")
    ap.add_argument("--board", help="Board UUID (defaults to first board in project).")
    ap.add_argument("--ground-net", default="GND", help="Ground net name (default: GND).")
    ap.add_argument(
        "--power-net",
        dest="power_nets",
        action="append",
        help="Explicit power net for decoupling checks (repeatable; auto-detected if omitted).",
    )
    ap.add_argument(
        "--keepout",
        dest="keepouts",
        action="append",
        type=parse_keepout,
        help="Rectangular keepout name:x0,y0,x1,y1 in mm (repeatable).",
    )
    ap.add_argument(
        "--allow-pad-via",
        action="append",
        help="Allow vias inside SMD pad REF.PAD or glob (repeatable, e.g. U4.21, 'U3.*').",
    )
    ap.add_argument(
        "--hole-keepout-mm",
        type=float,
        default=3.5,
        help="Minimum copper keepout radius around mounting holes in mm (default: 3.5).",
    )
    ap.add_argument(
        "--min-mounting-hole-mm",
        type=float,
        default=2.0,
        help="Minimum drill diameter in mm to classify an NPTH as a mounting hole (default: 2.0).",
    )
    ap.add_argument(
        "--short-segment-mm",
        type=float,
        default=DEFAULT_SHORT_SEGMENT_MM,
        help="Micro-segment threshold in mm (default: 0.1).",
    )
    ap.add_argument(
        "--long-bcu-run-mm",
        type=float,
        default=DEFAULT_LONG_BCU_RUN_MM,
        help="Report connected bottom non-GND runs longer than this in mm (default: 10.0).",
    )
    ap.add_argument(
        "--via-slot-pitch-mm",
        type=float,
        default=1.2,
        help="Max spacing in mm between non-GND vias to count as a via-row slot (default: 1.2).",
    )
    ap.add_argument(
        "--ep-area-mm2",
        type=float,
        default=DEFAULT_EXPOSED_PAD_AREA_MM2,
        help="Minimum GND SMD pad area in mm^2 auto-classified as thermal/exposed pad (default: 1.5).",
    )
    ap.add_argument(
        "--edge-component-mm",
        type=float,
        default=DEFAULT_EDGE_COMPONENT_MM,
        help="Flag components closer than this to the board edge in mm (default: 2.5).",
    )
    ap.add_argument(
        "--connector-gap-mm",
        type=float,
        default=DEFAULT_CONNECTOR_GAP_MM,
        help="Target minimum body gap between connectors in mm (default: 2.0).",
    )
    ap.add_argument(
        "--drc",
        action="store_true",
        help="Run pcb.refill_zones + pcb.check_design (uses writable in-memory session; never saves).",
    )
    ap.add_argument(
        "--assembly",
        action="store_true",
        help="Run pcb.check_assembly.",
    )
    ap.add_argument(
        "--json",
        action="store_true",
        help="Print full JSON report instead of human-readable summary.",
    )
    return ap


def main() -> int:
    args = build_parser().parse_args()
    report = run_audit(args)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_summary(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
