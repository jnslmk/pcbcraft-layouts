# Layer 3 — PCBCraft Automated Tooling & Geometry Audit

Run all automated checks against the saved native PCBCraft project (`pcbcraft-cli 0.1.1`). Treat every `unknown` or `unsupported` report as an **unchecked gap**, never as a pass.

---

## 1. Physical stackup prerequisite

Inspect `project.board.setup.stackup` before running any power analysis:
- Confirm `finished_thickness_nm` is set (e.g., `1_600_000` for 1.6 mm FR-4).
- Confirm every copper stratum defines `thickness_nm` (e.g., `35_000` for 1 oz outer copper, `17_500` for 0.5 oz inner copper) and `thickness_basis` (`"nominal"` or `"minimum"`).
- Confirm every dielectric stratum defines `thickness_nm` summing with copper to `finished_thickness_nm`.

If missing, update via `pcb.set_board_setup` (on a live editor session before saving, or on a rehearsal copy) before running `pcb.analyze_track_capacity` or `pcb.analyze_voltage_drop`; otherwise both commands return `unknown` / `unknown_thickness`.

## 2. Pre-fill geometry audit (`audit_board.py`)

Run the bundled Python helper against the native project:

```sh
python3 .agents/skills/pcbcraft-design-review/scripts/audit_board.py \
  --project /abs/path/to/board/project \
  --drc --assembly
```

Optional flags for board-specific checks:
- `--keepout name:x0,y0,x1,y1` (repeatable, mm) — verify zero tracks/vias inside antenna, shield, or mechanical keepouts.
- `--hole-keepout-mm 3.5` — check copper/via clearance around mounting holes (`non_plated_holes` and `H*` footprints).
- `--allow-pad-via REF.PAD` (repeatable) — mark intentional exposed-pad thermal vias so only *unexpected* vias in SMD pads trigger failures.
- `--ground-net GND` — ground net name (default `GND`).
- `--power-net NAME` (repeatable) — power nets for decoupling-capacitor proximity reporting.
- `--json` — emit structured JSON for archiving or diffing.

What `audit_board.py` measures natively from PCBCraft `inspect_project`:
1. **Stackup completeness:** flags missing `finished_thickness_nm` or stratum `thickness_nm`.
2. **Track micro-segments (`< 0.1 mm`):** catches segments that trigger PCBCraft zone-fill `Budget` errors before refilling.
3. **Layer lengths & bottom-layer share:** total length per copper layer, `B.Cu` share %, and connected non-GND bottom runs `> 10 mm`.
4. **Cross-layer ground-plane crossings:** checks `Top` non-GND tracks intersecting `Bottom` non-GND tracks (cross-layer only—explicitly avoiding same-layer bugs) and detects tight non-GND via-row clusters that slot the plane.
5. **Return-via proximity:** center-to-center distance from every non-GND via to its nearest `GND` via (`≤ 1.0 mm`, `≤ 1.6 mm`, worst offenders).
6. **Unexpected vias in SMD pads:** distinguishes allowed/large exposed pads from signal SMD pads.
7. **Keepouts, mounting holes & copper-to-edge clearances:** checks board outline edge margins and supplied keepout rectangles.
8. **Connector gaps & component-to-edge margins:** flags footprints `< 2.5 mm` from the board edge (requiring edge rails) and tight adjacent connector (`J*`) body gaps.
9. **Decoupling-capacitor proximity:** reports `C*` distance to nearest `U*` power pad and cap `GND` pad distance to nearest `GND` via.

## 3. Zone refill & reload DRC

Zone fills are **not persisted** in native PCBCraft board files, and headless MCP sessions **cannot save**:

1. Ensure `0` track segments `< 0.1 mm` (prevents `pcb.refill_zones` `Budget` failures).
2. Save the project in the **live desktop editor** (`file.save`).
3. Reopen the saved on-disk project in a clean headless session (or reload in the editor), run:
   - `pcb.refill_zones` (`{"board": "<board-uuid>"}`)
   - `pcb.check_design` (`{"board": "<board-uuid>"}`)
4. Confirm **`design_check.total == 0`** across the expected zone count (`len(board.zones)`).
5. **KiCad import caveat:** After `pcbcraft-cli import-kicad`, silkscreen-clearance DRC can differ between the immediate import and the post-Save native editor state. Always run final `pcb.check_design` on a project saved from the live PCBCraft editor.

## 4. IPC-2221 track current capacity (`pcb.analyze_track_capacity`)

Run once per power rail (e.g., `VBUS`, `+5V`, `+3V3`, `+3V3A`, boost/motor rails) with an explicit worst-case current and allowed temperature rise (typically `10 K`):

```json
{
  "command": "pcb.analyze_track_capacity",
  "inspect": false,
  "params": {
    "board": "<board-uuid>",
    "target": {
      "kind": "persistent",
      "project": "<project-uuid>",
      "scope": {"kind": "board", "id": "<board-uuid>"},
      "net": "<net-uuid>"
    },
    "current": {"value": "0.5", "unit": "A"},
    "temperature_rise": {"value": "10", "unit": "K"}
  }
}
```

Coverage boundaries to record explicitly:
- Checks **tracks only**; **vias, pads, and zone copper are not checked**—verify via count/current manually for every power layer transition.
- **Branch currents are not resolved**; every segment on the net is tested against the full requested current (conservative on branched nets—note any local low-current spur flagged by full-trunk current).
- Any `unknown_thickness` status is a `FAIL` until stackup thickness is set.

## 5. DC voltage drop (`pcb.analyze_voltage_drop`)

Run per power rail from source pad (e.g., USB VBUS, regulator VOUT, boost cathode) to each major load pad with realistic per-load currents:

```json
{
  "command": "pcb.analyze_voltage_drop",
  "inspect": false,
  "params": {
    "board": "<board-uuid>",
    "target": {
      "kind": "persistent",
      "project": "<project-uuid>",
      "scope": {"kind": "board", "id": "<board-uuid>"},
      "net": "<net-uuid>"
    },
    "source": {"footprint": "footprint-N", "pad": "5"},
    "loads": [
      {"target": {"footprint": "footprint-M", "pad": "2"}, "current": {"value": "0.355", "unit": "A"}}
    ],
    "temperature_rise": {"value": "10", "unit": "K"},
    "max_drop": {"value": "0.05", "unit": "V"}
  }
}
```

Coverage boundaries to record explicitly:
- Reports **optimistic (35 µm plating)** and **pessimistic (20 µm plating)** bounds across tracks and via barrels.
- **Parallel copper paths** (e.g., double-routed power rings, overlapping fanouts, or tracks crossing a zone) report **`unsupported`**. Never mark an `unsupported` net as `PASS`; flag it explicitly and verify worst-case resistance `R = ρ·L/(w·t)` manually.
- Always run `pcb.refill_zones` beforehand if the analyzed net includes a copper zone.

## 6. Assembly orientation check (`pcb.check_assembly`)

Run `pcb.check_assembly` (`{"board": "<board-uuid>"}`) to catch polarized library packages missing Pin-1/polarity marks or zero-orientation metadata (IPC-7351 §§7.3.1, 16). Combine with a manual pre-order 2D CPL preview check at the PCBA vendor (Layer 2 item 44), because `pcb.check_assembly` skips legacy/imported footprints lacking explicit orientation metadata.
