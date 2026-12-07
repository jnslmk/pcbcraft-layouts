# Layer 4 — Per-Subsystem Adversarial Datasheet Review Protocol

Automated DRC checks geometry, not electrical correctness. Run an **independent adversarial review** for each subsystem present on the board—actively trying to break the design using primary component datasheets.

For multi-subsystem boards, dispatch one subagent per subsystem in parallel (passing the schematic/netlist/BOM slice and board geometry metrics) and synthesize all findings into the final review table.

---

## Rules of engagement

1. **Cite primary datasheets.** Every rating, pin number, reset state, threshold, and derating claim must reference the exact part datasheet (section/table/figure or exact spec value)—never rely on memory or schematic comments.
2. **Calculate; never assume.** Compute voltage dividers, current limits, RC time constants, MOSFET `V_GS` / `R_DS(on)` margins, power dissipation (`ΔT = P · θ_JA`), and DC-bias derated capacitance numerically.
3. **Measure; never eyeball.** Verify pad pitch, drill diameters, pin-1 orientation, body clearances, and trace lengths from the native footprint definitions and coordinates.
4. **Assume the schematic has a subtle bug until proven otherwise.** Flag any unverified parameter or unobtainable datasheet figure as `OPEN`, never `PASS`.

---

## Subsystem review briefs

Evaluate every subsystem that exists on the board; mark absent subsystems `N/A`.

### 1. Power tree & USB / external power entry
- **Current budget:** Sum worst-case coincident loads (RF TX peaks, motors/coils, LEDs, external headers) vs. USB/adapter limits, PTC hold/trip currents (including derating at elevated ambient temperature), and regulator current limits.
- **Abs-max & protection coordination:** Compare input TVS clamping voltage at surge current against every downstream IC's absolute maximum `V_IN`. Check reverse-current backfeeding paths (e.g., external supply or powered expansion header backfeeding into an unpowered regulator or USB host).
- **Regulator stability & thermal margin:** Check input/output capacitor effective capacitance **after DC-bias derating** and ESR against the regulator's stability region. Compute worst-case LDO `P_diss` and junction temperature `T_J = T_A + P · θ_JA`.
- **USB-C compliance:** Verify separate `5.1 kΩ` pull-downs on `CC1`/`CC2` (sink), `VBUS` bulk capacitance (`≤ 10 µF` inrush limit per USB spec, or soft-start load switch), `D+`/`D-` ESD capacitance vs. USB speed, and series resistor values.

### 2. Switching regulators & inductive drivers (buck/boost, relays, H-bridges, motors)
- **Voltage & current ratings:** Check switch abs-max, Schottky diode reverse voltage and average/peak current, inductor saturation current `I_sat` vs. peak switch current `I_L(peak)` (including startup/inrush), and output capacitor voltage rating + DC-bias effective capacitance at `V_out`.
- **Compensation & feedback:** Check feedback divider values (and resistor voltage ratings at high `V_out`), `COMP` network stability against derated `C_out`, and routing of sensitive `FB` traces away from `SW` and inductors.
- **Inductive turn-off & clamping:** Verify flyback diode / TVS path, peak clamping voltage vs. driver `V_DS(max)` / `VM(max)`, and energy handling for worst-case stalled or switched loads.
- **Safe state during reset/boot:** Verify pull-downs on enable, PWM, and bridge inputs overpower MCU reset weak pull-ups (Rule 3) and keep high-voltage/inductive stages disabled until firmware explicitly enables them.

### 3. Connectors, mechanical interfaces & footprint verification
- **Pin-by-pin & pitch check:** Compare every connector footprint (`J*`, `SW*`, `U*` custom/imported packages) against the exact MPN datasheet mechanical drawing: pin numbering order, pin pitch, pad width/length, drill diameter (accounting for plating tolerance), locating peg diameters (plated vs. unplated), and mating plug clearance/keyway direction.
- **Component collisions & plug access:** Verify adjacent connector body gaps allow physical plug insertion/latching; check mounting hole screw-head/standoff radius keepouts (`M2`/`M2.5`/`M3` washer diameter) against nearby tall components and copper.
- **CPL orientation hazards:** Flag symmetric-looking or EasyEDA-inconsistent footprints (tactile switches where 90° shorts nets, LEDs, polarized relays, QFN Pin-1 dots, connectors with reversed Pin-1 origin) for mandatory 2D PCBA preview inspection.

### 4. Analog, audio & sensor chains
- **Operating point & headroom:** Verify bias voltages, common-mode input ranges, coupling capacitor high-pass corner `f_c = 1 / (2π R C)`, bleed resistors to prevent switch/relay pops, and gain/attenuation against real transducers (e.g., capsule clipping diodes, sensor output impedance).
- **Noise & ground coupling:** Trace exact return currents of bias networks, input shields/sleeves, and analog references; confirm zero shared impedance with switching/coil/digital return paths and verify clamping diodes do not clip normal signal peaks or leak bias current.
- **External wiring faults:** Check what happens if an external cable shorts to GND, opens, plugs in hot, or receives ESD while unpowered or powered.

### 5. Digital interfaces, MCU pins & strapping/reset states
- **Pin-table audit:** Cross-check **every** MCU pin assignment against the MCU datasheet pinout and errata:
  - Boot-strapping pins (ensure external pulls/loads cannot force wrong boot mode or flash voltage);
  - Pins reserved for internal flash/PSRAM/USB/JTAG;
  - Exact reset-time state (`Hi-Z`, `WPU`, `WPD`, driven output, glitch pulses during ROM boot);
  - Input-only pins, ADC channels unavailable during Wi-Fi, or non-5 V-tolerant pins exposed to `> VDD`.
- **Logic thresholds & pull sizing:** Calculate `V_OH`/`V_OL` and `V_IH`/`V_IL` across all dividers, level shifters, series protection resistors, open-drain buses (I2C pull-up rise time vs. bus capacitance and `I_OL`), and internal weak pulls (`WPU`/`WPD` conflicts).
- **Clock & high-speed integrity:** Verify crystal load capacitors (`C_L` formula including stray capacitance) or module clock routing, series termination, and bus contention/back-powering on UART/SWD headers.

### 6. Firmware, bring-up & security contracts
- **Hardware-to-firmware handoff list:** Extract every non-obvious firmware requirement forced by the hardware (disabled internal pulls, active-low vs. active-high polarities, startup sequencing delays, current-limit fault monitoring, known upstream driver bugs, watchdog/I2C recovery, OTA partition sizing, debug-port lock policy).
- **Bring-up observability:** Confirm a technician can power up safely (current-limited bench supply), verify every rail in sequence, enter bootloader/recovery without special jigs, and probe every bus during fault isolation.
