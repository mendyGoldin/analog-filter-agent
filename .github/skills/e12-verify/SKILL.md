---
name: e12-verify
description: Specification extraction, engineering rationale logging, SPICE measurement commands, and pytest verification workflow.
---
# E12 Verification & Telemetry Workflow
0. **Start Clean & Extract Explicit Spec:** At the start of a new user prompt, delete old trace snapshots (`rm -rf reports/traces reports/notes.json circuits/rc_lowpass.cir circuits/filter.cir`) and write `spec.json` with keys: `filter_type` (`"lowpass"` or `"highpass"`, explicitly requested by the user), `target_hz` (float), `tolerance_pct` (float, default `5.0`), `gain_db` (float, default `0.0`), `stopband_hz` (float, if requested), and `min_atten_db` (positive float, if requested).
1. **Log Engineering Rationale Before EVERY Run:** Before EVERY SINGLE `uv run pytest` execution (including syntax/measurement fixes, not just topology changes), inspect how many `reports/traces/run_*.json` files currently exist (`N`) and write the entry for `"iter_{N+1}"` in `reports/notes.json` with a clear 2–3 sentence explanation of the topology, component choices, and changes from the previous run.
2. **Write Netlist (`circuits/filter.cir`) with Appropriate `.meas` Commands:**
   - **Control Block Rules:** Always place `quit` as the very last command before `.endc`. Do NOT write manual `wrdata` commands inside `.control` — `pytest` automatically captures the Bode trace from `ngspice`.
   - For **Low-Pass**: measure `vdb_pass` at `~target_hz / 100`, `f_3db when vdb(out)=vdb_pass-3.0 fall=1`, `vdb_peak max vdb(out) from=10 to=<stopband_hz>`, and `vdb_stop` at `stopband_hz`.
   - For **High-Pass**: measure `vdb_pass` in the flat passband (`~target_hz * 10`, well below op-amp GBW roll-off), `f_3db when vdb(out)=vdb_pass-3.0 rise=1`, `vdb_peak max vdb(out) from=<stopband_hz> to=<target_hz * 15>`, and `vdb_stop` at `stopband_hz`.
3. **Simulate & Validate via Pytest ONLY:** Run `uv run pytest` after every circuit update.
