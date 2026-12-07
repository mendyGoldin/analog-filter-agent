# Controlled Tuning Record

## Method

The filter is assessed against the complete frequency mask in `spec.json`, using the finite-GBW op-amp model, the 10 kOhm output load, and operating-point headroom checks. A tuning change is isolated to the circuit or its documented design assumptions; each verification run is captured in `runs/log.jsonl` with its circuit hash and measured band results. This lets the run and its measurements be tied to the exact netlist without repeating the simulation.

## Applied design constraints

The repository's `.github/skills/filter-rules/SKILL.md` already requires finite-GBW op-amp models and suitable biasing for single-supply circuits; those rules were applied here rather than newly introduced in this task. The `LM358` model has approximately 1 MHz gain-bandwidth product and models input offset, output resistance, and output limits. The selected 5 V design uses three buffered first-order high-pass sections, biased from a divider-generated 2 V reference, followed by a referenced gain stage. This is intentionally not a symmetric mid-supply reference: the signal reference is 2 V above VEE and 3 V below VCC.

## Iteration record

| Iteration | Controlled change | Evidence and result |
| --- | --- | --- |
| Prior committed circuit | Dual-rail TL072 band-pass configuration | The earlier netlist and mask differ from the current high-pass task. No comparable captured simulation result was found, so no numerical before/after claim is made. |
| Existing current-design traces | High-pass mask with finite-GBW LM358 and 2 V divider reference | Traces `iter_30.json` and `iter_31.json` show identical measurements: 12.7786 to 14.0352 dB passband gain, -17.4677 dB maximum stopband gain, and 0.8143 error score. They lack circuit hashes, so they are evidence of repeated results, not a reproducible netlist-to-netlist comparison. |
| Current logged run | Same 5 V high-pass mask, 10 kOhm load, and 2 V reference | The measured result, headroom, error score, and circuit hash are in `runs/log.jsonl` after `uv run pytest -q`. They match the older traces' reported figures. |
| Reporting harness | Append one JSONL record per filter verification and enforce `RUN_BUDGET` (default 12); add deterministic offline checks in `score.py` | The scorecard reads the existing run record; it does not invoke ngspice. |

The finite-GBW and suitable single-supply bias requirements were already present in `.github/skills/filter-rules/SKILL.md`; this task applied and documented them rather than claiming to add new rules. No circuit parameter was changed as part of this infrastructure task. The earlier dual-rail band-pass is not a controlled baseline for the present high-pass mask; a numerical before/after tuning comparison would require logged netlist hashes and otherwise identical specifications.
