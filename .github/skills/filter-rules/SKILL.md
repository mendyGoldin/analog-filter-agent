# Filter Design Rules
- **Strict E12 Series:** Every discrete resistor and capacitor outside `.subckt` must strictly belong to the E12 series (`1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2` × $10^n$).
- **No Direct ngspice Calls:** NEVER run `ngspice` directly in bash. The ONLY way to simulate and verify a circuit is by running `uv run pytest`, which executes `ngspice` internally, records telemetry, and reports exact measurements on failure.
- **Mandatory Topology Escalation Ladder (NEVER skip rungs):**
  You MUST build, write to `circuits/rc_lowpass.cir`, and execute `uv run pytest` on each rung in order before advancing to the next rung:
  - **Rung 1 (1st-Order Stage):** Build a 1st-order RC stage (with a non-inverting `LM358` buffer/gain stage if `gain_db > 0`). Run `uv run pytest` and observe failure.
  - **Rung 2 (2nd-Order Sallen-Key):** Upgrade to an active Sallen-Key stage (`X_AMP vplus vminus vout LM358`). Run `uv run pytest` and observe failure (high-gain Q-peaking, oscillation, or `Rout` stopband feedthrough).
  - **Rung 3 (2nd-Order Multiple Feedback — MFB):** Switch topology to an inverting MFB stage (`R1` in->n1, `R2` n1->vminus, `R3` n1->out, `C1` n1->0, `C2` vminus->out, `X_AMP 0 vminus out <MODEL>`). Run `uv run pytest` and observe failure.
  - **Rung 4 (3rd-Order Cascaded Stage):** Cascade a passive 1st-order RC stage (`R_POST`, `C_POST`) onto the output of the active 2nd-order stage, and refine E12 series/parallel pairs or op-amp model (`TL072`/`NE5532`) until `uv run pytest` passes.
- **Op-Amp Progression (No Ideal Op-Amps):** Always use a finite-GBW `.subckt`. Start active trials with `LM358` (`A0=1e5, GBW=1MHz, C_POLE=15.915u, R_OUT=75`) and upgrade to `TL072` (`A0=2e5, GBW=3MHz, C_POLE=10.61u, R_OUT=50`) or `NE5532` (`A0=1e5, GBW=10MHz, C_POLE=1.5915u, R_OUT=20`) only after `uv run pytest` reveals bandwidth/phase issues.
- **Passband Flatness:** Keep `vdb_peak - vdb_pass <= 1.0 dB`. Save the netlist in `circuits/rc_lowpass.cir`.
