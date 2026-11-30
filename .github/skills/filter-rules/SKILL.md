# Filter Design Rules
- **Strict E12 Series:** Every discrete resistor and capacitor outside `.subckt` must strictly belong to the E12 series (`1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2` × $10^n$).
- **No Mental Math:** Never predict circuit behavior without running `ngspice -b` and `pytest`.
- **Mandatory Topology Escalation Ladder (NEVER skip rungs):**
  Do NOT jump to a complex topology on iteration 1. You MUST climb these rungs one by one, moving to the next rung ONLY after `ngspice` + `pytest` proves the current rung fails a physical spec:
  - **Rung 1 (1st-Order Stage):** Start with a 1st-order passive RC (or a non-inverting op-amp stage + 1st-order RC if `gain_db > 0`). Simulate and test.
  - **Rung 2 (2nd-Order Sallen-Key):** Upgrade to an active Sallen-Key stage (`X_AMP vplus vminus vout <MODEL>`). Simulate and test. (Note: at high gain `> 9.5 dB` or high frequency, `ngspice` will reveal Q-peaking, oscillation, or `Rout` stopband feedthrough).
  - **Rung 3 (2nd-Order Multiple Feedback — MFB):** When Sallen-Key fails stability, ripple, or stopband feedthrough, switch topology to an inverting MFB stage (`R1` in->n1, `R2` n1->vminus, `R3` n1->out, `C1` n1->0, `C2` vminus->out, `X_AMP 0 vminus out <MODEL>`). Simulate and test.
  - **Rung 4 (3rd-Order Cascaded Stage):** When a 2nd-order stage cannot achieve the required stopband attenuation, cascade a passive 1st-order RC stage (`R_POST`, `C_POST`) onto the output of the active 2nd-order stage.
- **Component Combination Escalation:** On each new topology rung, try single E12 components first. Only combine two E12 resistors in series or parallel when single E12 parts cannot hit the cutoff frequency tolerance.
- **Op-Amp Progression (No Ideal Op-Amps):** Always use a finite-GBW `.subckt`. Start active designs with `LM358` (`A0=1e5, GBW=1MHz, C_POLE=15.915u, R_OUT=75`) and upgrade to `TL072` (`A0=2e5, GBW=3MHz, C_POLE=10.61u, R_OUT=50`) or `NE5532` (`A0=1e5, GBW=10MHz, C_POLE=1.5915u, R_OUT=20`) only after observing bandwidth/phase issues in `ngspice`.
- **Passband Flatness:** Keep `vdb_peak - vdb_pass <= 1.0 dB`. Save the netlist in `circuits/rc_lowpass.cir`.
