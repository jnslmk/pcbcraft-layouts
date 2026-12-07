# Project-local skills

This directory holds project-local agent skills for designing and verifying PCBs in `pcbcraft-layouts`.

## Installed skills

| Skill | Purpose | Source |
| --- | --- | --- |
| [`pcbcraft-design-review`](skills/pcbcraft-design-review/SKILL.md) | Unified 4-layer PCB hardware, layout, DFM, PCBCraft tooling, and adversarial datasheet review suite (includes `scripts/audit_board.py`). | Authored locally for `pcbcraft-layouts` (synthesized from Predictable Designs' hardware rules, sourced Espressif/TI/ADI/ST/Omron/JLCPCB layout guidelines, and `rotary-phone-usb` lessons learned). |
| [`firmware-review`](skills/firmware-review/SKILL.md) | Firmware security, reliability, and hardware-contract verification (unique credentials, signed A/B OTA rollback, readout protection, watchdog/I2C recovery, GPIO/sequencing contracts). Invoked only on firmware creation or review. | Split out from Predictable Designs Rules 5, 10, 16, 20 and hardware-to-firmware bring-up contracts. |

## Helper script dependencies

`skills/pcbcraft-design-review/scripts/audit_board.py` uses only the Python 3 standard library and invokes `pcbcraft-cli` from `PATH`. No virtual environment or third-party packages are required.

## Updating

When upgrading `pcbcraft` / `pcbcraft-cli`, re-check command names, parameter schemas (`describe_command`), and gotchas in `skills/pcbcraft-design-review/references/pcbcraft-tooling.md` and `docs/pcbcraft-workflow.md`.
