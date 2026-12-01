---
name: filter-rules
description: Strict E12 component discretization, finite-GBW op-amp models, and supported low-pass/high-pass analog filter topologies.
---
# Filter Design Rules
- **Strict E12 Series:** Every discrete resistor and capacitor outside `.subckt` must strictly belong to the E12 series (`1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2` × $10^n$).
- **No Direct ngspice Calls:** NEVER run `ngspice` directly in bash. Simulate and verify circuits exclusively via `uv run pytest`, which executes `ngspice` internally, records telemetry, and reports exact measurements.
- **Supported Filter Types & Topologies (`lowpass` and `highpass`):**
  - **Low-Pass Topologies:**
    1. **1st-Order Passive RC:** Series `R`, shunt `C`.
    2. **2nd-Order Active Sallen-Key (Non-Inverting):** Series `R1, R2`, feedback `C1`, shunt `C2`.
    3. **2nd-Order Active MFB (Inverting):** For high gain (`> 7 dB`) or eliminating high-frequency stopband feedthrough.
    4. **3rd-Order Cascaded (Max 1–2 Op-Amps):** Place a 1st-order passive RC stage at the input followed by a 2nd-order Sallen-Key or MFB active stage (so the op-amp buffers the output).
  - **High-Pass Topologies:**
    1. **1st-Order Passive CR:** Series `C` (`in -> out`), shunt `R` (`out -> 0`) for `-20 dB/decade` below cutoff with `0 dB` gain.
    2. **2nd-Order Active High-Pass Sallen-Key (Non-Inverting):** Series `C1` (`in -> mid`), series `C2` (`mid -> vplus`), feedback `R1` (`mid -> out`), shunt `R2` (`vplus -> 0`), plus non-inverting gain resistors `R_G, R_F`. Ensure op-amp GBW is well above the passband measurement frequency so GBW roll-off does not attenuate the passband.
    3. **2nd-Order Active High-Pass MFB (Inverting):** Series `C1` (`in -> n1`), `C2` (`n1 -> vminus`), `C3` (`n1 -> out`), shunt `R1` (`n1 -> 0`), feedback `R2` (`vminus -> out`), `X_AMP 0 vminus out <MODEL>`.
    4. **3rd-Order Cascaded High-Pass (Max 1–2 Op-Amps):** Place a 1st-order passive CR stage at the input followed by a 2nd-order active high-pass Sallen-Key or MFB stage (so the op-amp buffers the output).
- **Realistic Op-Amp Models (No Ideal Op-Amps):** Always instantiate a finite-GBW `.subckt` (`LM358`: `A0=1e5, GBW=1MHz, C_POLE=15.915u, R_OUT=75`; `TL072`: `A0=2e5, GBW=3MHz, C_POLE=10.61u, R_OUT=50`; `NE5532`: `A0=1e5, GBW=10MHz, C_POLE=1.5915u, R_OUT=20`).
- **Passband Flatness:** Keep `vdb_peak - vdb_pass <= 1.0 dB`. Save the netlist in `circuits/filter.cir`.
