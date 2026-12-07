# Layer 2 — Sourced Layout, Signal Integrity & JLCPCB DFM Checklist

Board-agnostic 45-item engineering checklist generalized from Espressif ESP32-S3 Hardware Design Guidelines, TI SLYT512, TI SLVA680, ADI Analog Dialogue ("Grounding (Again)"), ST USBLC6-2 datasheet, Omron Relay Technical Pages, and JLCPCB PCB/PCBA capabilities.

Tags: **`[2L]`** applies specifically to 2-layer boards. **`(judgment)`** marks engineering convention rather than a verbatim number from a cited vendor document. Always confirm live fab-house capability limits before ordering.

---

## Architectural decisions to settle up front

- **D1 (`[2L]` Ground-plane discipline):** Keep the bottom layer a near-solid GND plane and route components/signals predominantly on top. Treat bottom-layer traces as short jumpers (`≤ 10 mm` target) with GND stitching vias on both sides, keeping jumpers out from under high-speed pairs, sensitive analog/ADC nets, RF modules, and switching/LDO loops.
- **D2 (2-layer vs. 4-layer trade-off):** 2-layer with strict D1 discipline is acceptable for moderate-density boards with low-to-medium speed buses (e.g., USB 2.0 FS, audio I2S, slow GPIO). Escalate to 4-layer (`Top Sig / L2 Solid GND / L3 Power / Bottom Sig`) when high-speed impedance control (USB HS, Ethernet, MIPI, DDR), dense BGA/QFN fanout, or strict analog noise floors cannot close without cutting the bottom reference plane.
- **D3 (Unified ground plane):** Use **one unified GND plane** partitioned physically by subsystem (digital, analog, power/switching) rather than splitting `AGND`/`DGND` planes.

---

## A. Grounding and return paths

1. **`[2L]` Continuous bottom GND pour:** Bottom layer is a continuous GND plane; non-GND bottom traces stay minimal, target `≤ 10 mm` connected runs, and stay outside sensitive keepout regions (USB, analog/codec, RF module, LDO/regulator loops). *(Espressif, TI SLYT512)*
2. **Cross-layer plane-crossing check:** Verify critical top-layer nets (USB, clocks, I2S/SPI, analog inputs/outputs, feedback nodes) cross zero bottom-layer gaps or non-GND traces. *(TI SLYT512)*
3. **Physical subsystem partitioning:** Digital/MCU/USB, sensitive analog/audio, and high-current/switching/inductive domains occupy distinct board regions; digital traces do not intrude into analog areas on any layer. *(TI SLYT512)*
4. **Board-wide GND via stitching:** Dense stitching grid (`≤ 5 mm` pitch; `λ/20` at 2.4 GHz in FR-4 ≈ 3 mm) near RF/antenna, clocks, USB, and switching converters; `~9–10 mm` pitch elsewhere; continuous perimeter edge fence without large un-stitched edge gaps. *(Espressif, judgment)*
5. **No isolated copper islands & full pad ties:** Enable `remove_unconnected_islands: true` (or stitch every island with `≥ 2` vias). Component GND pads tie directly to the pour with full contact/short vias rather than long thin traces. *(Espressif)*
6. **Return vias at signal layer transitions:** Place a GND return via within `~1 mm` center-to-center of every fast/clock/differential signal via (Espressif specifies a pair of GND return vias at USB transitions). *(Espressif, judgment)*

## B. Power and decoupling

7. **MCU / RF module bulk + bypass decoupling:** Place bulk (`10 µF`) and high-frequency (`0.1 µF`) capacitors directly at supply pins (`≤ 2–3 mm`), with dedicated GND vias directly at each capacitor's ground pad. *(Espressif)*
8. **Power trace widths & multi-via transitions:** Main high-current supply trunks meet IPC-2221 / vendor width rules (e.g., `≥ 25 mil` / `0.635 mm` for `3.3 V` RF module trunks; `≥ 10 mil` / `0.25 mm` minimum for secondary power spurs). Use `≥ 2` parallel vias whenever a power trunk changes layers. *(Espressif)*
9. **Peak surge current & regulator decoupling:** Supply and regulator are sized for worst-case coincident peaks (e.g., Wi-Fi TX bursts + active peripherals). Regulator input/output caps sit within `~2 mm` of pins, returning to a common local GND via cluster. *(Vendor datasheets, judgment)*
10. **Analog IC / ADC / codec decoupling:** Place `0.1 µF` + bulk (`10 µF`) decoupling directly on each `DVDD`/`PVDD`/`AVDD` pin and place reference caps (`VMID`/`VREF`/`ADCVREF`/`DACVREF`) right at the pins with local GND vias. *(ADI/TI/codec datasheets)*
11. **Filtered analog rail placement:** Place analog ferrite beads or post-regulators and their downstream bulk/bypass caps right next to the analog IC supply pin—not back at the main LDO. Keep the filtered analog trace away from RF, USB, switching nodes, and relays. *(TI SLYT512, judgment)*
12. **Reset / enable RC delay & noise immunity:** MCU reset/enable pin (`EN`/`NRST`/`CHIP_PU`) has its datasheet RC delay (e.g., `10 kΩ` + `1 µF`) placed next to the pin, routed short on a single layer, with a series current-limiting resistor (`~100 Ω`) if driven by a tactile reset switch. *(Espressif / MCU datasheet)*

## C. High-speed & USB differential pairs

13. **Differential pair routing & impedance:** Route `D+`/`D-` (or other diff pairs) parallel, equal-length, over continuous unbroken GND, minimizing or eliminating vias. Match `90 Ω ±10%` differential impedance (using coplanar-with-ground geometry on 2L `1.6 mm` FR-4 or a 4L stackup); for USB 2.0 FS (`12 Mbit/s`), keep total length short (`≤ 50 mm` target) if impedance is relaxed. *(Espressif, JLCPCB impedance calculator, judgment)*
14. **Series damping resistors:** Place `22–33 Ω` series resistors (and optional DNP shunt cap pads where specified) close to the MCU/transceiver USB pins. *(Espressif)*
15. **High-speed / connector separation from RF:** Keep USB receptacles and high-speed traces as far as possible from any RF antenna (ideally on the opposite board edge). *(Espressif)*
16. **USB-C receptacle pin tie & CC resistors:** Tie `A6`/`B6` (`D+`) and `A7`/`B7` (`D-`) directly at the receptacle with minimal stub. Stitch metal shell tabs to GND with multiple vias and keep non-GND top copper out from under the metal shell. Provide **separate `5.1 kΩ` pull-downs on `CC1` and `CC2`** for UFP/sink devices (never tie `CC1` and `CC2` together to one resistor). *(USB Type-C spec)*

## D. Wireless modules and antennas *(mark `N/A` if non-RF)*

17. **Antenna overhang / board-edge placement:** PCB/chip antenna extends past the base-board edge with its feed point at the edge, or sits in an open 3-sided board cutout per the module's keepout drawing (never mid-board in a 4-sided hole). *(Espressif / RF module datasheet)*
18. **All-layer antenna copper keepout:** Zero copper pours, traces, vias, or components on **every** layer inside the datasheet antenna keepout zone (notch both top and bottom pours). *(RF module datasheet)*
19. **Enclosure & metal clearance:** Antenna maintains `≥ 15 mm` clearance in all directions inside the final enclosure from metal parts, fasteners/standoffs, batteries, speakers/bells, and wire harnesses. *(Espressif / RF module datasheet)*
20. **Module exposed pad & solid body ground:** Module thermal/GND pad uses the datasheet via array stitched to the solid ground plane; keep the ground plane unbroken beneath the non-antenna body of the module. *(RF module datasheet)*
21. **Noise-source clearance from antenna:** Keep switching regulators, relays, coils, high-speed clocks, and debug/UART headers away from the antenna end; guard nearby UART/control lines with GND pours and stitching vias. *(Espressif)*

## E. Mixed-signal & analog/audio *(mark `N/A` if digital-only)*

22. **Single-ground IC tie:** Connect analog IC `AGND`, `DGND`, and exposed pad directly to the unified GND plane via short local vias at the pins (per D3). *(TI SLYT512, ADI)*
23. **Partition-aligned IC orientation:** Orient mixed-signal ICs so digital pins (`MCLK`/`SCLK`/`I2C`/`SPI`) face the MCU/digital zone and analog pins (`MIC`/`AIN`/`OUT`/`VREF`) face the analog zone without digital traces crossing the analog side. *(TI SLYT512)*
24. **Fast clock isolation:** Route fast audio/ADC clocks (e.g., `MCLK` up to `12.288 MHz`) short, flanked by GND pour, with a `22–33 Ω` series damping resistor at the source and `≥ 3 mm` spacing from sensitive analog inputs/outputs. *(judgment)*
25. **Differential analog input pairing & quiet bias:** Route differential inputs (`MICP`/`MICN`, `AINP`/`AINN`) tightly paired and length-matched through coupling caps; filter analog bias through quiet local RC stages returned to the analog IC's local GND vias. *(judgment)*
26. **Analog output & relay/switch contact isolation:** Route differential outputs tightly paired through coupling caps/bleeders; keep signal relay contacts and audio paths separated from coil drive traces, MOSFET switches, and digital lines. *(TI SLYT512)*
27. **External analog jack isolation & ground-loop control:** Keep passive external jack paths inside the analog partition with zero digital crossings; protect plug-detect/switch pins with series-R + clamp diodes, and intentionally design sleeve grounding (direct local analog tie vs. ground-lift resistor) with documented DC return behavior. *(judgment)*

## F. Switching converters, relays & inductive loads *(mark `N/A` if none)*

28. **Flyback / freewheeling diode loop:** Place flyback diodes right across relay/solenoid coils (`< 5 mm` loop) with reverse breakdown voltage `≥ 10×` supply voltage and forward current rating exceeding peak coil current. *(Omron Relay Technical Pages, judgment)*
29. **Tight high-di/dt loops & analog isolation:** Keep switching loops (boost/buck `SW` node, inductor, Schottky diode, output cap, H-bridge `VM`/bulk cap, relay coil → MOSFET → GND) compact, `100 %` on the component layer with zero vias on `SW` nodes, protected by a solid underlying GND plane, separated from analog and RF partitions, with gate pull-down resistors placed right at the MOSFET/driver. *(TI SLYT512, SMPS datasheets)*

## G. ESD protection and external connectors

30. **Flow-through TVS placement:** Place ESD/TVS devices as close to the external connector as design rules allow; route protected lines **through** the TVS pads with zero stubs and zero vias between connector and TVS, returning TVS GND directly to the plane via adjacent vias (`10 mm` of trace adds ~6 nH / ~144 V inductive overshoot during fast ESD edges). *(ST USBLC6-2, TI SLVA680)*
31. **Local rail bypass at ESD array:** Place a `100 nF` capacitor from the rail (`VBUS`/`+3V3`) to GND directly at the TVS/ESD IC's supply pin when the device clamps to a rail (e.g., `USBLC6-2SC6`). *(ST USBLC6-2)*
32. **Unprotected-zone keepout & corner geometry:** Treat the region between the external connector and its TVS as a keepout for protected/unrelated traces; use 45° or curved traces (no 90° corners) in the unprotected path. *(TI SLVA680)*
33. **External switch & header RC/ESD filtering:** On mechanical switches, cords, and expansion headers, place ESD clamps, series resistors, and shunt capacitors right at the connector—as the first parts the signal meets—with each shunt cap grounded by its own local via so bounce/ESD stays at the board edge. *(TI SLVA680)*

## H. Manufacturability: JLCPCB DFM

34. **Trace width and spacing:** Meet fab absolute minimums (`≥ 0.10/0.10 mm` on 2L 1 oz; `≥ 0.09/0.09 mm` on 4L); default to `≥ 0.15/0.15 mm` (`≥ 0.20 mm` clearance) wherever routing allows. Pad-to-track clearance `≥ 0.10 mm`. *(JLCPCB capabilities, judgment)*
35. **Via & PTH annular rings:** Via drill `≥ 0.15 mm` / pad `≥ 0.25 mm` absolute minimum (`0.30 mm` drill / `0.60 mm` pad default for standard stitching), hole-to-hole `≥ 0.20 mm`; PTH annular ring `≥ 0.18 mm` min (`≥ 0.25 mm` recommended on 2L). *(JLCPCB capabilities, judgment)*
36. **Copper-to-edge clearance:** Routed copper `≥ 0.20 mm` from board edge (`0.30–0.50 mm` pour pullback recommended; more for V-cut panels). *(JLCPCB capabilities, judgment)*
37. **Solder mask dams on fine-pitch parts:** Verify solder mask expansion leaves `≥ 0.10 mm` mask dam (green mask) or `≥ 0.13 mm` (black/white/other colors) between fine-pitch QFN/LQFP pads (`0.4 mm` pitch requires careful Gerber verification). *(JLCPCB capabilities)*
38. **Via-in-pad & exposed-pad paste:** Allow zero unexpected vias in SMD signal pads. For intentional thermal/GND vias inside exposed pads (QFN, WSON, HSOP, RF module), order **tented vias** (or resin-plugged via-in-pad) and verify a **windowpane (segmented) solder-paste aperture** to prevent solder wicking, voids, or component floating. *(JLCPCB Via-in-Pad & PCBA Terms)*
39. **Footprint density & library verification:** Footprints follow **IPC-7351B Medium or Low density** (JLCPCB does not support High-density land patterns for standard PCBA). Cross-check connector pitch, drill sizes, and locating peg diameters against exact part datasheets. *(JLCPCB PCBA Terms)*

## I. Thermal and reflow balance

40. **Linear regulator & power-IC dissipation:** Calculate worst-case `P = (V_in - V_out) · I_load` and `ΔT = P · θ_JA`. Give hot SOT-23/SOT-25/QFN packages adequate copper pour (`≥ 1 cm²` where needed) plus thermal via clusters to the opposite plane, and locate them away from thermally/noise-sensitive analog ICs and antennas. *(Component datasheets, judgment)*
41. **Copper balance & thermal reliefs:** Balance copper across top and bottom layers to limit reflow warpage. Use thermal reliefs on small passive (`0402`/`0603`) pads attached to copper pours to prevent tombstoning and cold joints. *(JLCPCB PCBA Terms)*

## J. Assembly, fiducials and silkscreen

42. **Fiducials:** Place `3–4` non-collinear board-level fiducials (`1.0 mm` bare copper dot, `2.0 mm` solder-mask opening, `≥ 3.35 mm` from board edge including mask clearance) with local copper keepouts, or confirm fab-added rails/fiducials. *(JLCPCB Fiducials guide)*
43. **Component-to-edge clearance & rails:** Keep component bodies `≥ 2.5 mm` from the board edge, or explicitly plan for `≥ 5 mm` edge rails (mandatory when edge-flush USB connectors, switches, or overhanging antennas sit `< 2.5 mm` from the edge). *(JLCPCB PCBA Terms)*
44. **Silkscreen legibility, polarity & 2D CPL preview:** Silkscreen stroke `≥ 0.15 mm`, text height `≥ 1.0 mm`, pad clearance `≥ 0.15 mm`. Mark Pin 1 and polarity clearly on every diode, LED, polarized capacitor, QFN/IC, relay, and connector (square Pad 1 + visible Pin-1 mark). **Before ordering PCBA, verify every polarized part, tactile switch (90° rotation can short bridged pins!), LED, relay, QFN, and connector keyway in the fab's 2D placement preview.** *(JLCPCB capabilities)*

## K. Testability and bring-up

45. **Accessible bring-up test pads:** Provide top-side `≥ 1.0 mm` test pads (or accessible header pins) for every power rail (pre- and post-protection/filtering), `≥ 2` GND pads, reset/boot/strapping pins (keeping strapping pins unloaded by test circuits), UART/debug interfaces (away from RF antenna), and unprobeable leadless IC buses. *(Espressif / bring-up best practice)*
