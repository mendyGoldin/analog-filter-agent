---
name: filter-rules
description: Mandatory engineering rules for analog filter design, E12 component selection, ngspice simulation, and test protection. Always apply when designing or modifying circuits.
---

# Analog Filter Design Rules

1. **E12 Standard Values Only:** Every resistor and capacitor in a SPICE netlist MUST use standard E12 mantissa values (`1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2` multiplied by powers of 10). Never use arbitrary values like `1.59k` or `3.18n`.
2. **No Mental Simulation:** Never claim a circuit meets cutoff frequency ($f_{-3\text{dB}}$), passband gain ($A_0$), or stopband attenuation ($A_{\text{stop}}$) requirements based on hand formulas alone. Every metric must come from an actual `ngspice -b` simulation log or measurement file.
3. **Netlist Location & Format:** Save all SPICE netlists inside `circuits/` with a `.cir` extension. Include an `.ac dec 100 ...` analysis and `.meas` statements (or `.print ac`) so results can be parsed deterministically.
4. **Protect Specification Tests:** Never edit, delete, or weaken files inside `tests/`. If a design fails a test, adjust the E12 component values in `circuits/`, never the test thresholds.
5. **Reproducibility:** Use `uv run pytest -q` to verify designs. Keep temporary logs out of `tests/`.

- **Iterative Refinement:** Always start with the simplest 2-component topology (one resistor, one capacitor) in iteration 1 and verify it with `ngspice` and `pytest`. Only introduce series or parallel resistor combinations in subsequent iterations if `pytest` fails.

- **Autonomous Topology Selection:** Do not ask the user which circuit topology to use. Infer it from functional requirements: choose a passive 1st-order RC filter for standard roll-off (-20 dB/decade), and upgrade to a 2nd-order filter (two-stage RC or Sallen-Key) only when the specification requires steeper stopband attenuation or passband gain. Save the active netlist in `circuits/rc_lowpass.cir`.
