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

6. **Visual Trace Report:** Record every design iteration (initial attempt and any retry after test failure) into `reports/run_trace.json` with keys `user_request`, `glossary_mapping`, `target_hz`, and `iterations` (list of `components`, `reasoning`, `simulated_f3db_hz`, `meaning`, `passed`), then run `uv run python scripts/render_trace.py` to generate `reports/latest_run.html`.

0. **Spec Extraction:** Before designing, translate the user's functional prompt into `spec.json` with keys: `target_hz` (float), `tolerance_pct` (float, default `5.0`), and if stopband attenuation is requested, `stopband_hz` (float) and `min_atten_db` (positive float), and measure `vdb_stop` at `stopband_hz` in SPICE `.meas`.

- If passband gain or specific op-amp parameters (`GBW`, `A0`, `Rout`) are specified in the prompt, include `gain_db` (float) in `spec.json` and measure `vdb_pass` at $f_{\text{target}}/100$ in SPICE `.meas` (measuring `f_3db` at `vdb_pass - 3.0` dB). Mention the selected op-amp model and its `A0`, `GBW`, `Rout`, and `Rf/Rg` values in `reports/run_trace.json`.

- Always measure `meas ac vdb_peak max vdb(out) from=10 to=<stopband_hz>` in SPICE `.meas` and print `vdb_peak` so `pytest` can verify passband flatness (`vdb_peak <= vdb_pass + 1.0`).
