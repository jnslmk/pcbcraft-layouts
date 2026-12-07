# PCBCraft layout instructions

## Source and layout

- Keep each board in `boards/<snake_case_board>/` with its authoritative native PCBCraft project (project folder or `.pc` archive) and a board `README.md` documenting architecture, power/current budget, stackup, mechanical constraints, and verification baseline.
- Write generated deliverables (Gerber ZIPs, drill files, BOM, CPL, renders) to `exports/<board>/`; they are untracked. Keep durable repository-wide docs in `docs/`.
- Add scripts beside a board only for intentional reproducible generators, autorouting pipelines, or board-specific checks. State clearly whether a script generates the project or edits it; keep one source of truth.
- Put disposable rehearsal copies, recovery snapshots, and inspection captures under ignored `.codex-tmp/<task>/`, creating it on demand.

## Load the applicable review skill

- **PCB schematic, placement, routing, BOM, or fab signoff:** Read [`.agents/skills/pcbcraft-design-review/SKILL.md`](.agents/skills/pcbcraft-design-review/SKILL.md) before reviewing or modifying power delivery, grounding, RF/antenna keepouts, ESD protection, mechanical interfaces, or signing off for fabrication/PCBA.
- **Firmware creation or review only:** Read [`.agents/skills/firmware-review/SKILL.md`](.agents/skills/firmware-review/SKILL.md) only when writing, modifying, or reviewing firmware for a board (security, OTA rollback, readout protection, watchdog/I2C recovery, and pin/sequencing contracts).

## Connect and preserve the working design

1. Read [`docs/pcbcraft-workflow.md`](docs/pcbcraft-workflow.md) before troubleshooting live MCP, headless sessions, or KiCad imports. Match command parameters to the installed `pcbcraft-cli` (`0.1.1`) via `describe_command` rather than guessing.
2. **Live vs. headless:** Edit interactively through a live desktop MCP bridge (`pcbcraft-cli mcp --connection-file FILE` or `--connect PORT --token-file FILE`). Headless `pcbcraft-cli mcp --project PATH` runs an isolated snapshot and **cannot save** (`file.save` requires a live editor); use headless sessions for read-only audits (`--read-only`) and rehearsals on copies in `.codex-tmp/<task>/`.
3. Inspect the active project (`inspect_project` and, when live, `inspect_editor`) before mutating. Preserve dirty user work; resolve ambiguous targets before opening or replacing a project.
4. Serialize mutations against a shared MCP session. Run parallel read-only checks in separate headless `--read-only` sessions.
5. Inspect the project again after any `file.save` or `file.save_as` — saving can adopt project metadata even when the revision stays unchanged.

## Stackup and known PCBCraft `0.1.1` gotchas

- **Define physical stackup before power analysis.** Write copper thickness (`thickness_nm` + `thickness_basis`, e.g., `35_000` nm / 1 oz nominal) and dielectric / `finished_thickness_nm` (`1_600_000` nm for standard 2-layer 1.6 mm FR-4, or explicit 4-layer strata) via `pcb.set_board_setup` before calling `pcb.analyze_track_capacity` or `pcb.analyze_voltage_drop`; unspecified thicknesses cause both commands to report `unknown`.
- **Eliminate `< 0.1 mm` track segments before zone fill.** Sub-0.1 mm track segments trigger zone-fill `Budget` errors in PCBCraft. Weld or remove micro-segments before running `pcb.refill_zones`.
- **Verify reload DRC after saving.** Because headless sessions cannot persist and live zone fills are transient in storage, save in the live editor, reload from disk (or open the saved copy in a fresh headless session), run `pcb.refill_zones`, and confirm `pcb.check_design` reports `total: 0` across every expected zone.
- **`import-kicad` silkscreen clearance discrepancy.** A freshly imported KiCad board can report different silkscreen-clearance results than the same board after saving in the live PCBCraft editor (which writes board silkscreen settings and footprint reference geometry). Re-run `pcb.check_design` on the saved native project before treating silkscreen as clean.
- **`pcb.analyze_voltage_drop` parallel-copper limit.** Nets with parallel copper paths or tracks crossing a zone report `unsupported` rather than a drop value. Flag `unsupported` nets explicitly and verify them manually or with an external calculation; never treat `unsupported` as a pass.

## Verify and deliver changed boards

1. Run `.agents/skills/pcbcraft-design-review/scripts/audit_board.py` against the saved project to catch micro-segments, cross-layer ground-plane cuts, missing return vias, unexpected vias in SMD pads, and edge/keepout issues.
2. Verify physical stackup is populated, refill zones (`pcb.refill_zones`), and confirm `pcb.check_design` passes with `total: 0` on a reloaded snapshot.
3. Run `pcb.check_assembly` and power analyses (`pcb.analyze_track_capacity` and `pcb.analyze_voltage_drop`) with explicit load currents on every power rail.
4. For release or fab handoff, complete all four layers of `pcbcraft-design-review` and account for every item with its rubric verdict.
5. Export fabrication/assembly files to `exports/<board>/` when requested. Commit or push only when requested; use Conventional Commits on local branches.
