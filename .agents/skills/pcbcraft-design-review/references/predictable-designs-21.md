# Layer 1 — Predictable Designs 21 Hardware Design Rules

Board-agnostic verification guide for John Teel's 21 Hardware Design Rules. Evaluate every rule against the schematic, BOM, layout, enclosure constraints, and firmware plan; assign a rubric verdict (`PASS`, `PARTIAL`, `FAIL`, `ACCEPTED`, `OPEN`, `FIRMWARE/TODO`, or `N/A`) with concrete evidence.

---

## Power, batteries & protection

### 1. Never design your own AC-to-DC power supply
- **Check:** Mains AC-to-DC conversion uses a certified external power adapter (USB-C / barrel / DIN) or a pre-certified isolated AC-DC module rather than a custom mains primary circuit.
- **Fail triggers:** Custom offline flyback/buck/capacitive-dropper mains supply on the board without safety agency certification plan, creepage/clearance isolation, and fusing.

### 2. Never charge a lithium battery without a dedicated charger IC and battery protection
- **Check:** Any Li-Ion / LiPo cell has (a) a dedicated CC/CV charger IC with an NTC thermistor wired to the battery pack (or explicit cold/hot cutoff) and (b) independent primary protection (over-charge, over-discharge, over-current, short-circuit) via a pack PCM or onboard protection IC.
- **Note:** Mark `N/A` only if the design has no rechargeable lithium cell.

### 3. Never leave a MOSFET gate or driver enable floating during reset
- **Check:** Every power MOSFET gate, relay driver, boost/buck enable, H-bridge input, and motor/solenoid control pin has a physical pull-down (or safe-state pull-up) resistor sized to hold the safe state while the MCU is unpowered, held in reset, or in bootloader mode.
- **Critical datasheet check:** Verify the **exact MCU pin reset, boot-strapping, JTAG, and internal weak pull-up/pull-down (`WPU`/`WPD`) states** from the MCU datasheet—not just schematic intent. For example, a `100 kΩ` pull-down fails against an active `~45 kΩ` internal `WPU` on a JTAG pin during reset; size external pulls (e.g., `4.7 kΩ`) so `V_pin < V_IL` worst-case across process variation.

### 9. Never skip input protection
- **Check:** Every external power input includes:
  - Over-current protection (PTC resettable fuse, fuse, or current-limited load switch);
  - Reverse-polarity protection (PFET, ideal diode, Schottky, or keyed USB-C with VBUS clamp);
  - **Over-voltage / surge protection (power TVS or OVP IC) whose clamping voltage at peak surge stays below the downstream regulator's absolute maximum input rating.**
- **Common trap:** Do not rely solely on a signal-line ESD array (e.g., `USBLC6-2SC6`, whose clamping voltage can reach ~12–17 V under ESD/surge) to protect a `6.5 V` abs-max LDO or load switch on `VBUS`. Verify `V_clamp(TVS)` vs. `V_abs_max(downstream ICs)`.

### 11. Never trust a capacitor's printed value
- **Check:** Verify **X5R/X7R DC-bias derating curves** (and temperature/tolerance derating) at the actual operating DC voltage for every critical capacitor—especially:
  - High-voltage boost/buck outputs (e.g., a `4.7 µF 50 V 0603` X5R at `28 V` can lose >70% capacitance; prefer larger `1206` X7R or parallel parts);
  - Small `0402`/`0603` decoupling and regulator output capacitors against LDO/DC-DC minimum effective capacitance and ESR stability bounds;
  - Compensation, timing, and audio coupling/filter capacitors (use `C0G`/`NP0` where capacitance stability matters).

### 13. Never skip ESD protection on every external or user-touchable connection
- **Check:** Inventory **every** connector, jack, button, switch, cord, and expansion header a human or cable can touch (USB, audio jacks, handset/sensor cords, external switches, UART/I2C headers).
- **Layout check:** Each exposed net has a TVS/ESD clamp (or verified series-R + clamp + shunt-C network) placed **flow-through right at the connector** with zero stubs, no vias ahead of the clamp, and a dedicated low-inductance GND via at the clamp ground pin.

### 18. Never ignore quiescent current in a battery product
- **Check:** Sum total sleep-mode current across every always-on path: regulator `I_q`, supervisor/charger leakage, pull-up/pull-down and feedback voltage dividers (e.g., `V / (R1 + R2)`), LED indicators, floating inputs, and reverse-bias leakage through protection diodes. Compare against target battery life and plan µA hardware measurement on bring-up.
- **Note:** Mark `N/A` for strictly mains/USB-powered boards without battery backup.

---

## Grounding, RF, stitching & layout integrity

### 6. Never use a bare wireless chip in your first product
- **Check:** Wi-Fi, BLE, Zigbee, LoRa, or cellular radios use a pre-certified RF module (FCC/CE/TELEC modular grant) rather than a bare SoC + discrete matching network/crystal/balun, unless the team explicitly owns RF tuning and full intentional-radiator certification (`ACCEPTED` with rationale).

### 7. Never break the ground plane under a signal
- **Check:**
  - Verify **cross-layer crossings**: check `F.Cu` (`Top`) signal traces against **`B.Cu` (`Bottom`) non-GND tracks** (never run a same-layer-only intersection bug that misses cross-layer slot cuts).
  - Inspect for **via-row slots** (closely spaced non-GND vias whose antipads merge into a narrow barrier across the ground plane).
  - Verify **GND return vias within ~1 mm** (center-to-center) of fast/clock/differential signal layer transitions.
  - Evaluate **2-layer vs. 4-layer** honestly: if high-speed signals, switching loops, or sensitive analog paths must cross bottom-layer cuts or exceed acceptable bottom-layer slicing, recommend 4-layer (`Sig / Solid GND / Power / Sig`) instead of rationalizing a shredded plane.

### 8. Never put copper under an antenna
- **Check:** Confirm zero copper pours, zero traces, zero vias, and zero components on **all** layers inside the module datasheet's antenna keepout zone (and board cutout/overhang region).
- **Mechanical check:** Check distance from the antenna keepout to **metal mounting screws, standoffs, shields, battery packs, speakers/bells, and harnesses** — enforce `≥ 15 mm` clearance (or the module datasheet's specified clearance) in all directions. Mark enclosure clearance `OPEN` until verified against the physical housing.

### 14. Never star ground a mixed-signal board blindly
- **Check:** Mixed-signal (MCU + audio codec / ADC / sensor) boards use **one unified solid GND plane** with strict **physical partitioning** (digital section vs. analog section vs. switching/power section), tying `AGND`, `DGND`, and exposed pads directly to the unified plane at the IC.
- **Fail triggers:** Split `AGND`/`DGND` planes bridged by a long narrow trace, a ferrite bead in the ground return, or any signal crossing a ground split.

### 17. Never leave the board without stitching vias
- **Check:** Confirm dense GND stitching vias near RF modules/antennas, crystals/clocks, USB/high-speed paths, and switching converters (`≤ 5 mm` pitch; `λ/20` at 2.4 GHz in FR-4 is ~3 mm), sparse stitching across open pours (`~9–10 mm`), a **continuous perimeter edge fence** without large un-stitched gaps, and return vias at signal layer transitions.

### 21. Never put connectors on opposite edges of the board
- **Check:** Inspect physical placement of all external cables/connectors. Placing external cables on opposite edges turns the PCB into a dipole antenna driven by common-mode noise across the ground plane.
- **Mitigation if unavoidable:** Group external connectors on one edge/corner away from noisy switching regulators and clocks. If mechanical form factor forces connectors onto multiple edges, verify common-mode chokes/ferrites, tight return paths, clean shield-to-GND termination, and document as `ACCEPTED` with EMC rationale.

---

## Testability, firmware & security

### 5. Never ship one default password on every unit
- **Check:** Any networked/BLE/Wi-Fi device provisions unique per-device credentials, ephemeral pairing, or first-boot provisioning—never a hardcoded shared password (required by UK PSTI, EU RED cybersecurity delegated act, and California SB-327). Record as `FIRMWARE/TODO` if firmware is not yet written, or `N/A` if the board has no network/user authentication surface.

### 10. Never ship without a secure, recoverable firmware update path
- **Check:** Flash sizing supports **dual-bank A/B OTA rollback** (or verified bootloader recovery), firmware images are cryptographically signed, and a fallback recovery method (boot strap button, USB DFU/CDC, or UART header) exists on hardware. Mark `FIRMWARE/TODO` for software-only pieces once hardware flash/recovery support is confirmed.

### 16. Never leave the debug port open with no readout protection
- **Check:** For commercial/production builds, plan readout protection, flash encryption, and disabling SWD/JTAG/UART debug access in production fuses (`FIRMWARE/TODO` / `OPEN`).
- **DIY / open-hardware exception:** For personal prototypes or open-source hobby boards, keeping SWD/UART/USB debug open is `ACCEPTED` when documented explicitly.

### 19. Never design a board without test points
- **Check:** Confirm accessible (`≥ 1.0 mm` top-side pad or header pin) test points on:
  - **Every power rail**, including pre-fuse (`VBUS`), post-fuse (`+5V`), regulated rails (`+3V3`, analog rails), and switched/boost rails;
  - **At least 2 GND test points** (spaced across digital and analog/power zones for short oscilloscope ground springs);
  - **Programming, reset, and boot-strap pins** (without capacitive/resistive loading that breaks strapping);
  - **Every communication bus (I2C, SPI, I2S, UART) and critical leadless package pin (QFN/WSON/BGA)** that cannot be probed directly on component leads.

### 20. Never ship with the watchdog timer turned off
- **Check:** Firmware architecture specifies a hardware watchdog timer fed **from the main application task after health checks pass** (never blindly from a periodic timer ISR), plus deterministic **I2C bus-hang recovery** (9 SCL clock pulses + STOP condition on boot/timeout) whenever external I2C devices exist. Track as `FIRMWARE/TODO` during hardware review.

---

## Mechanical & enclosure DFM

### 4. Never use more separate plastic pieces than you need
- **Check:** Review enclosure/mechanical architecture (if part of the project) for unnecessary multi-piece assemblies, brackets, or covers that inflate tooling/assembly cost and tolerance stacks. Mark `OPEN` if enclosure design is deferred, or `N/A` for bare-PCB projects.

### 12. Never ignore undercuts in a molded part
- **Check:** If injection molding is planned, confirm connector cutouts, retention clips, and mounting bosses avoid unnecessary side-actions/undercuts and respect draft angles. Mark `N/A` for 3D-printed/off-the-shelf enclosures or bare boards, `OPEN` if molding is planned later.

### 15. Never trust snap fits tuned on a 3D printer
- **Check:** Verify the PCB mounting strategy uses **screws/bosses/standoffs** (with proper mounting holes and copper keepouts on the PCB) rather than relying on FDM/SLA-tuned plastic snap fits to carry over to injection-molded production plastic. If snap fits are used for production, validate in production-grade CNC plastic or resin.
