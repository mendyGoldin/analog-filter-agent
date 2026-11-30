# Filter Design Rules
- **Strict E12 Series:** All discrete passive resistors and capacitors (`R1`, `C1`, etc. outside `.subckt`) must strictly belong to the E12 standard series (`1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2` × $10^n$).
- **No Mental Math:** Never estimate cutoff frequency, gain, or Q in text. Always verify via `ngspice -b`.
- **Iterative Refinement:** Start with the simplest valid topology in iteration 1. Upgrade topology, switch op-amp model, or combine E12 components when `pytest` fails.
- **Autonomous Topology Selection:** Infer topology from functional specs and upgrade across iterations if needed:
  1. **1st-Order Passive RC:** Default starting topology when `gain_db == 0` and roll-off requirement is <= 20 dB/decade.
  2. **2nd-Order Active Sallen-Key (Non-Inverting):** Use for 2nd-order roll-off (`~40 dB/decade`) with moderate passband gain (`0 to 7 dB`) and low/moderate Q (`X_AMP vplus vminus vout <MODEL>`).
  3. **2nd-Order Active Multiple Feedback (MFB, Inverting):** Use when passband gain > `7 dB`, high Q (sharp corner / low ripple), or when Sallen-Key suffers from high-frequency stopband feedthrough via `Rout`. Pinout: `R1` (in to n1), `R2` (n1 to vminus), `R3` (n1 to out), `C1` (n1 to 0), `C2` (vminus to out), `X_AMP 0 vminus out <MODEL>`, DC gain magnitude $|A_0| = R_3 / R_1$.
  4. **3rd-Order Cascaded Stage:** Cascade an active 2nd-order stage (Sallen-Key or MFB) with a 1st-order passive RC output stage (`R_POST`, `C_POST`) when stopband attenuation requires > `45 dB/decade`.
- **Op-Amp Progression (No Ideal Op-Amps):** Always instantiate a finite-GBW op-amp subcircuit (`X_AMP ... <MODEL>`). Start active trials with `LM358` (`A0=1e5`, `GBW=1MHz` via `R_POLE=1k, C_POLE=15.915u`, `R_OUT=75`) and upgrade to `TL072` (`A0=2e5, GBW=3MHz, C_POLE=10.61u, R_OUT=50`) or `NE5532` (`A0=1e5, GBW=10MHz, C_POLE=1.5915u, R_OUT=20`) if phase lag or peaking appears in `ngspice`.
- **Passband Flatness:** Keep passband peaking (`vdb_peak - vdb_pass`) below `1.0 dB`. Save the circuit in `circuits/rc_lowpass.cir`.
