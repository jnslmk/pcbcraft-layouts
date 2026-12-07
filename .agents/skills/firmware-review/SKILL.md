---
name: firmware-review
description: Verify embedded firmware created for a board against security, reliability, and hardware-contract checks (unique per-device credentials, signed dual-bank OTA rollback, debug readout protection, watchdog and I2C bus-hang recovery, and board pin/power sequencing contracts). Use when creating, modifying, or reviewing firmware for a board—not during PCB schematic or layout work.
---

# Firmware Review

Verify embedded firmware against security, reliability, and hardware-to-firmware interface requirements before shipping or flashing onto hardware. Run this skill only during firmware creation, modification, or bring-up code review.

## Scope and inputs

Read the board's `README.md` (pin map, reset/pull caveats, power sequencing, fault pins) alongside the firmware source, partition table, build configuration, and bootloader/security settings.

## Checklist

### 1. Security & credentials (Predictable Designs Rules 5, 10, 16)

- **Rule 5 — Unique credentials (no shared default password):** Networked, BLE, or Wi-Fi devices provision unique per-device credentials, ephemeral pairing, or first-boot provisioning—never a hardcoded default password across units (required by UK PSTI, EU RED cybersecurity delegated act, and CA SB-327). Mark `N/A` if the firmware exposes no network or user authentication surface.
- **Rule 10 — Secure, recoverable firmware update path:** Configure a dual-bank A/B OTA partition layout with automatic rollback if the new image fails self-test/health checks, verify cryptographic signatures before booting updated images, and keep a documented recovery path (USB DFU/CDC reset, UART bootloader, or button-triggered recovery).
- **Rule 16 — Debug port readout protection & flash encryption:** For commercial/production builds, enable flash encryption/readout protection and disable production SWD/JTAG/UART debug readout via fuses or option bytes. For personal prototypes or open-hardware builds, keeping debug ports open is `ACCEPTED` when documented explicitly.

### 2. Reliability & fault recovery (Predictable Designs Rule 20)

- **Rule 20 — Watchdog timer:** Enable the hardware watchdog timer and feed it strictly from the main application task **after** core health checks pass—never blindly from a periodic timer ISR.
- **I2C / bus-hang recovery:** Whenever the firmware talks to external I2C peripherals, implement deterministic bus recovery on startup and timeout (clock 9 SCL pulses while checking SDA release, then issue a STOP condition before re-initializing the peripheral).
- **Fault monitoring & safe shutdown:** Monitor hardware fault outputs (e.g., load-switch `FAULT`, over-current/over-temperature pins) and drive inductive/high-voltage stages (relays, boost converters, H-bridges, motors) back to their safe idle state on fault or timeout.

### 3. Hardware-to-firmware contracts

Cross-check every hardware constraint from the board's `README.md` and schematic against the firmware initialization code:

- **GPIO pull configuration:** Explicitly disable or enable internal `WPU`/`WPD` resistors where external dividers or high-impedance circuits require it (e.g., disabling a ~45 kΩ internal weak pull-down that would drag a high-impedance sense pin below `V_IH`).
- **Signal polarities & boot states:** Verify active-low vs. active-high sense on switches, enables, relays, and status LEDs; confirm software never drives conflicting outputs (e.g., H-bridge shoot-through or prolonged brake states).
- **Power & peripheral sequencing:** Enforce required settle delays after enabling switched rails or boost converters before driving loads, and honor hardware interlocks in software too.
- **Sleep & quiescent power (battery devices):** Confirm unused peripherals, ADCs, radios, and pull-ups are powered down or isolated in sleep modes to match the target µA budget.
- **Driver, framework & USB caveats:** Check peripheral register defaults and known upstream framework bugs (e.g., codec analog vs. digital mic flags, USB endpoint ceilings, OS-specific descriptor flags).

## Verdict rubric

Assign one verdict to every item with file/line evidence:

| Verdict | Meaning |
| --- | --- |
| **PASS** | Implemented and verified in firmware source/config; cite exact file and symbol. |
| **PARTIAL** | Partially implemented; name the exact missing safeguard. |
| **FAIL** | Missing or broken requirement; state the defect and required firmware change. |
| **ACCEPTED** | Intentional deviation with explicit rationale and residual risk (e.g., open debug port on a hobby prototype). |
| **OPEN** | Blocked on an unresolved product/deployment decision (e.g., commercial vs. DIY target). |
| **N/A** | Does not apply to this firmware (state why in one phrase). |

## Completion criteria

A firmware review is complete only when every applicable rule above carries a verdict citing concrete firmware files/config, all board `README.md` hardware caveats are accounted for in initialization code, and zero `FAIL` items remain undocumented.
