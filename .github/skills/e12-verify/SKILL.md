---
name: e12-verify
description: Step-by-step workflow to snap ideal filter components to E12 values, run ngspice batch simulation, and verify frequency response metrics. Not for pure theoretical derivations without a netlist.
---

# E12 Snap & ngspice Verification Workflow

Follow these steps in order whenever designing or updating a filter circuit:

1. **Ideal Calculation:** Compute ideal $R$ and $C$ values from the target $f_{-3\text{dB}}$, $Q$, and $A_0$.
2. **E12 Snapping:** Map every $R$ and $C$ to the nearest standard E12 value. Check adjacent E12 pairs if the snapped product $R \cdot C$ shifts $f_{-3\text{dB}}$ beyond tolerance.
3. **Generate Netlist:** Write a clean SPICE netlist in `circuits/<filter_name>.cir` using standard SPICE suffixes (`k`, `meg`, `u`, `n`, `p`) and `.meas ac` directives for DC gain, $-3\text{ dB}$ frequency, and stopband attenuation.
4. **Simulate:** Run `ngspice -b circuits/<filter_name>.cir` via bash and inspect the measured values in stdout.
5. **Test Suite:** Run `uv run pytest -q` and report a concise summary table comparing target vs. simulated metrics and chosen E12 components.
