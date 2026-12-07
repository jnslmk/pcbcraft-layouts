# PCBCraft workflow and tool reference

Verified against installed `pcbcraft 0.1.1` and `pcbcraft-cli 0.1.1`.

## Connecting to PCBCraft

### Live desktop editor (required to save changes)

Launch the desktop app with a fresh private connection file path (PCBCraft refuses to overwrite an existing file):

```sh
MCP_CONNECTION="$(mktemp -u /tmp/pcbcraft-mcp.XXXXXX.json)"
pcbcraft --live-mcp-connection-file "$MCP_CONNECTION" /absolute/path/to/board/project
```

Connect an MCP client or script once the file appears:

```sh
pcbcraft-cli mcp --connection-file "$MCP_CONNECTION"
```

Or enable a local connection from an already-open desktop window via **Help (?) → Connect AI assistants… → Enable local connection** and connect with:

```sh
pcbcraft-cli mcp --connect PORT --token-file FILE
```

### Headless CLI (rehearsals and read-only audits)

Headless sessions load a snapshot in memory and **cannot persist changes to disk** (`file.save` and `file.save_as` are live-editor window commands).

```sh
# Read-only inspection, check_assembly, analyze_track_capacity, analyze_voltage_drop
pcbcraft-cli mcp --read-only --project /absolute/path/to/board/project

# Writable in-memory rehearsal (refill_zones, set_board_setup, check_design)
pcbcraft-cli mcp --project /absolute/path/to/rehearsal/copy
```

Note: `pcb.refill_zones` is a state mutation on the in-memory fill cache and requires a non-`--read-only` headless session (it still leaves disk untouched).

### KiCad import and project conversion

```sh
# Import schematic + board into a brand-new folder (destination must not exist)
pcbcraft-cli import-kicad --board path/to/design.kicad_pcb path/to/design.kicad_sch boards/<board>/project

# Convert older split projects or package a folder as a .pc ZIP archive
pcbcraft-cli convert SOURCE DESTINATION.pc
```

## Physical stackup prerequisite

`pcb.analyze_track_capacity` and `pcb.analyze_voltage_drop` refuse to guess unspecified copper or dielectric thicknesses and return `unknown` / `unknown_thickness` until the board setup defines them.

### Standard 2-layer 1.6 mm FR-4 (1 oz copper)

Inspect `project.board.setup`, update every stratum in `setup.stackup.strata`, and call `pcb.set_board_setup`:

- Copper strata (`Top`, `Bottom`): `thickness_nm: 35_000`, `thickness_basis: "nominal"` (or `"minimum"` for conservative plating bounds)
- Dielectric stratum (core): `thickness_nm: 1_530_000` (`1_600_000 - 2 * 35_000`)
- Stackup total: `finished_thickness_nm: 1_600_000`

### Standard 4-layer 1.6 mm FR-4 (e.g., JLCPCB JLC04161H-7628)

Populate all four copper strata (`35_000` nm outer 1 oz, `17_500` nm inner 0.5 oz) and all three dielectric strata (prepreg + core + prepreg summing to `finished_thickness_nm: 1_600_000`) matching the fab house's published stackup table before running track capacity or voltage drop checks.

## Verification sequence

1. **Pre-fill geometry audit:** Run `.agents/skills/pcbcraft-design-review/scripts/audit_board.py --project <path>` to confirm `0` segments `< 0.1 mm` and inspect cross-layer crossings, return-via spacing, SMD pad vias, and edge clearances.
2. **Zone refill:** Call `pcb.refill_zones` (`{"board": "<board-uuid>"}`). Zone fills are not stored in native board files, so refill after every fresh load before checking connectivity or pours.
3. **DRC:** Call `pcb.check_design` (`{"board": "<board-uuid>"}`). Confirm `design_check.total == 0` across the expected number of zones.
4. **Power analysis:**
   - `pcb.analyze_track_capacity` per power net with explicit `current` (`{"value": "...", "unit": "A"}`) and `temperature_rise` (`{"value": "10", "unit": "K"}`).
   - `pcb.analyze_voltage_drop` per power net with `source` pad, `loads` list (`target` + `current`), `temperature_rise`, and optional `max_drop`.
5. **Assembly orientation:** Call `pcb.check_assembly` (`{"board": "<board-uuid>"}`) to catch polarized footprints missing Pin-1/polarity markers or orientation declarations.
6. **Save and reload verification:** Save in the live editor (`file.save`), open the saved project in a clean headless session, run `pcb.refill_zones` + `pcb.check_design`, and confirm `total: 0`.

## Known `0.1.1` gotchas

| Gotcha | Symptom | Mitigation |
| --- | --- | --- |
| Track segments `< 0.1 mm` | `pcb.refill_zones` fails with a `Budget` error | Clean/weld micro-segments `< 0.1 mm` in generator or editor before refilling zones. |
| Missing stackup thicknesses | `analyze_track_capacity` / `analyze_voltage_drop` return `unknown` | Set `thickness_nm`, `thickness_basis`, and `finished_thickness_nm` via `pcb.set_board_setup` first. |
| Headless cannot save | `file.save` / `file.save_as` return refused/unavailable in headless MCP | Rehearse headless on a copy; apply edits via live MCP and save in the desktop editor. |
| Zone fills are not persisted | Freshly opened project shows unconnected GND/pour nets in DRC | Always run `pcb.refill_zones` before `pcb.check_design` or `pcb.analyze_voltage_drop`. |
| `import-kicad` silkscreen discrepancy | Silkscreen clearance DRC differs immediately after `import-kicad` vs after desktop Save | Open and save in the live editor, then re-run `pcb.check_design` on the reloaded native project. |
| Parallel copper in voltage drop | `pcb.analyze_voltage_drop` reports `unsupported` (parallel copper / zone crossing) | Never mark `unsupported` as PASS; document the reason and verify DC drop manually. |
| Track capacity coverage limits | Vias, pads, and zone copper are not checked; branch currents are not split | Check via current capacity separately (~0.5–1 A per 0.3 mm drill via depending on ΔT) and note conservative unbranched full-current assumptions. |
| Lock & staging files | `.<name>.pcbcraft-lock`, `.pcbcraft-save/`, `.pcbcraft-stage-*/` appear beside projects | Ignored in `.gitignore`; never commit lock or staging files. |
