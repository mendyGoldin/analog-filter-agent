# Filter Design Rules
- **Strict E12 Series:** Every discrete resistor and capacitor outside `.subckt` must strictly belong to the E12 series (`1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2` × $10^n$).
- **No Direct ngspice Calls:** NEVER run `ngspice` directly in bash. Simulate and verify circuits exclusively via `uv run pytest`, which executes `ngspice` internally, records telemetry, and reports exact measurements.
- **Intelligent Topology Selection:** Select the cleanest topology suited for the functional requirements, and switch or refine topology whenever `uv run pytest` exposes a physical limitation:
  1. **1st-Order Passive RC:** For simple `-20 dB/decade` roll-off with `0 dB` gain.
  2. **2nd-Order Active Sallen-Key (Non-Inverting):** For `~40 dB/decade` roll-off with moderate gain (`0 to 7 dB`) and moderate Q.
  3. **2nd-Order Active Multiple Feedback (MFB, Inverting):** For high gain (`> 7 dB`), high Q, or eliminating high-frequency stopband feedthrough (`R1` in->n1, `R2` n1->vminus, `R3` n1->out, `C1` n1->0, `C2` vminus->out, `X_AMP 0 vminus out <MODEL>`).
  4. **3rd-Order Cascaded Stage:** For sharp stopband attenuation (`> 45 dB/decade`), cascade a 1st-order stage with a 2nd-order Sallen-Key or MFB stage, splitting gain and Q across stages to ensure Butterworth flatness and wide op-amp bandwidth.
- **Realistic Op-Amp Models (No Ideal Op-Amps):** Always instantiate a finite-GBW `.subckt` (`LM358`: `A0=1e5, GBW=1MHz, C_POLE=15.915u, R_OUT=75`; `TL072`: `A0=2e5, GBW=3MHz, C_POLE=10.61u, R_OUT=50`; `NE5532`: `A0=1e5, GBW=10MHz, C_POLE=1.5915u, R_OUT=20`).
- **Passband Flatness:** Keep `vdb_peak - vdb_pass <= 1.0 dB`. Save the netlist in `circuits/rc_lowpass.cir`.
