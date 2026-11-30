# Filter Design Rules
- **Strict E12 Series:** All discrete passive resistors and capacitors (`R1`, `C1`, `Rf`, `Rg`, etc. outside `.subckt`) must strictly belong to the E12 standard series (`1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2` × $10^n$).
- **No Mental Math:** Never estimate cutoff frequency, gain, or Q in text. Always verify via `ngspice -b`.
- **Iterative Refinement:** Start with the simplest valid topology in iteration 1. Upgrade topology, switch op-amp model, or combine E12 components when `pytest` fails.
- **Autonomous Topology Selection:** Infer topology from functional specs. Use a 1st-order passive RC for standard `-20 dB/decade` roll-off; upgrade to an active 2nd-order Sallen-Key filter when steeper attenuation (`> 25 dB/decade`) or passband gain (`> 0 dB`) is required. Save the circuit in `circuits/rc_lowpass.cir`.
- **Realistic Op-Amp Selection (No Ideal Op-Amps):** Never use a bare ideal VCVS (`E_AMP ... 1e5`). Always instantiate an op-amp subcircuit (`X_AMP vplus vminus vout <MODEL_NAME>`) with finite DC gain (`E_GAIN`), dominant pole (`R_POLE = 1k`, `C_POLE = A0 / (2 * pi * 1k * GBW)`), and output resistance (`R_OUT`). Choose from this catalog (or custom user-requested op-amp specs) based on cutoff frequency:
  1. `LM358` (Low-power): `A0 = 1e5`, `GBW = 1 MHz` (`C_POLE = 15.915u`), `R_OUT = 75`
  2. `TL072` (General-purpose JFET): `A0 = 2e5`, `GBW = 3 MHz` (`C_POLE = 10.61u`), `R_OUT = 50`
  3. `NE5532` (High-speed): `A0 = 1e5`, `GBW = 10 MHz` (`C_POLE = 1.5915u`), `R_OUT = 20`
  If high-frequency phase lag from the op-amp shifts `f_3db` or causes peaking, upgrade to a higher-GBW op-amp model in the next iteration. Set passband gain using E12 feedback resistors `Rf` and `Rg` ($A_v = 1 + R_f/R_g$).

- **Op-Amp Progression:** In iteration 1 of any active filter, always start with `LM358` (`GBW = 1 MHz`). Only upgrade to `TL072` (`3 MHz`) or `NE5532` (`10 MHz`) in subsequent iterations after observing phase-induced peaking, `f_3db` shift, or high-frequency feedthrough in `ngspice`.
- **Passband Flatness:** Keep passband peaking (`vdb_peak - vdb_pass`) below `1.0 dB` by adjusting the $R_2 / R_1$ and $C_1 / C_2$ ratios based on `ngspice` results.
