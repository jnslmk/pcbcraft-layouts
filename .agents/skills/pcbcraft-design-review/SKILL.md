---
name: pcbcraft-design-review
description: Verify any PCBCraft schematic, layout, BOM, or pre-fabrication release across four layers: Predictable Designs 21 hardware rules, sourced SI/DFM/JLCPCB checklist, PCBCraft automated DRC/power/assembly checks, and adversarial per-subsystem datasheet reviews. Use after placement, routing, stitching, or BOM changes, before ordering fabrication/PCBA, or when auditing a board for hardware/layout soundness.
---

# PCBCraft Design Review

Audit any PCBCraft board systematically across four complementary layers. Measure every numerical claim from the native project, BOM, and datasheets; never eyeball renders.

## Review layers

Read each reference file as you enter its layer:

1. **Layer 1 — Hardware Fundamentals (21 Rules):** [`references/predictable-designs-21.md`](references/predictable-designs-21.md) — John Teel's 21 rules covering power, batteries, reset states, RF, grounding, protection, capacitor DC-bias, ESD, stitching, testability, watchdogs, connector placement, security, and enclosure DFM.
2. **Layer 2 — Sourced Layout, SI & JLCPCB DFM Checklist:** [`references/layout-dfm-checklist.md`](references/layout-dfm-checklist.md) — generalized 45-item checklist (sections A–K) sourced from Espressif, TI, ADI, ST, Omron, and JLCPCB.
3. **Layer 3 — PCBCraft Automated Tooling & Geometry Audit:** [`references/pcbcraft-tooling.md`](references/pcbcraft-tooling.md) + [`scripts/audit_board.py`](scripts/audit_board.py) — stackup verification, zone refill, reload DRC (`total: 0`), IPC-2221 track capacity, DC voltage drop, assembly orientation check, and native geometry checks.
4. **Layer 4 — Per-Subsystem Adversarial Datasheet Review:** [`references/adversarial-review.md`](references/adversarial-review.md) — independent datasheet-cited scrutiny of power/USB, switching/inductive drivers, connectors/footprints, analog/audio, digital/MCU reset pins, and firmware/security contracts.

## Execution sequence

1. **Establish scope and board baseline.** Inspect the project via `pcbcraft-cli mcp --read-only --project <path>` (or live MCP), plus the board's `README.md`, BOM/LCSC table, and generator scripts if present. Record board dimensions, layer count, stackup, component/net/track/via/zone counts, and whether the board is commercial or hobby/prototype (this governs security/enclosure rules such as Rule 5, 10, 16).
2. **Run Layer 3 first (objective measurements).** Execute `python3 .agents/skills/pcbcraft-design-review/scripts/audit_board.py --project <path>` (add `--drc` for zone refill + DRC, `--assembly` for orientation checks) and run `pcb.analyze_track_capacity` and `pcb.analyze_voltage_drop` on every power net with explicit load currents. Capture hard numbers before judging qualitative rules.
3. **Evaluate Layer 1 (21 Rules) and Layer 2 (Sections A–K).** Grade every item using measured data from step 2, schematic/BOM inspection, and datasheets. Re-check settled board-level architectural decisions (e.g., 2L vs. 4L, unified ground) only if measurements show violations or noise risk.
4. **Execute Layer 4 (Adversarial Datasheet Review).** Review each active subsystem independently (dispatch parallel subagents for multi-subsystem boards when appropriate). Verify exact pin numbers, absolute maximum ratings, reset/boot pull states, DC-bias derating, thermal dissipation, and footprint pitch/drill dimensions directly against primary datasheets.
5. **Deliver a complete verdict report.** Account for every rule/item in the active layers using the rubric below—never list failures alone. Include measured values, commit/revision IDs, unresolved `FAIL` items with concrete fixes, and every `OPEN` or `FIRMWARE/TODO` owner action.

## Verdict rubric

Assign exactly one verdict to every item across all four layers:

| Verdict | Meaning & required evidence |
| --- | --- |
| **PASS** | Meets the requirement; cite the measured value, calculation, or datasheet fact. |
| **PARTIAL** | Partially satisfies the requirement with a concrete gap; name what passes and what remains deficient. |
| **FAIL** | Violates the requirement or poses electrical/manufacturing/safety risk; state the exact defect and required fix. |
| **ACCEPTED** | Intentional deviation approved with explicit engineering rationale and documented residual risk (never use to hide an unmeasured unknown). |
| **OPEN** | Blocked on a user, mechanical, enclosure, or pre-order portal decision (e.g., 2D CPL rotation preview, enclosure antenna clearance); name the decision and owner. |
| **FIRMWARE/TODO** | Hardware supports the requirement, but correctness depends on a firmware or bring-up contract (e.g., disabling a weak pull-down, feeding the watchdog, OTA rollback); record the exact constraint. |
| **N/A** | Does not apply to this board (e.g., battery quiescent current on a USB-powered board, RF rules on a non-wireless board); state why in one phrase. |

## Completion criteria

A review is complete only when:
- All 21 rules (Layer 1) and all 45 checklist items (Layer 2) carry an explicit verdict and evidence.
- Layer 3 tooling outputs (stackup status, zone refill, reload DRC `total`, assembly check, power capacity/voltage drop including any `unsupported` nets, and geometry audit metrics) are reported verbatim.
- Every subsystem present on the board has been checked under Layer 4 with datasheet citations rather than assumptions.
- Zero `FAIL` items are silently downgraded to `ACCEPTED` without explicit user signoff, and zero `unsupported` or `unknown` tool results are reported as `PASS`.
