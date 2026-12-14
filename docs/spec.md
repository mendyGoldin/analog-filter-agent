# Specification: analog-filter-agent

## Goal
Synthesize and verify E12-based active analog filters meeting frequency-mask and single-supply headroom requirements using `ngspice`.

## Constraints
- Standard E12 components and non-ideal op-amp models from `models/opamps.lib` (`LM358` on `VCC = 5.0 V`, `VEE = 0.0 V`, `load_ohms = 10000.0`).
- Verification run budget capped at `DEFAULT_MAX_RUNS = 12` (overridable via positive integer `RUN_BUDGET`).
- Offline scoring in `score.py` runs locally with no LLM calls and without re-running `ngspice`.

## Non-goals
- Sensor-to-MCU DC level-shifting / ADC Analog Front-End design.
- Automated schematic layout generation (`circuits/filter.asc`).

## The boundary
- Input: frequency mask and supply specification in `spec.json` (plus optional specs in `benchmarks/`).
- Output: netlist `circuits/filter.cir`, verification log `runs/log.jsonl`, and report `docs/design-report.md`.

## Anti-goals
- Editing, deleting, or skipping committed tests under `tests/`.
- Claiming `PASS` in `docs/design-report.md` when the latest entry in `runs/log.jsonl` failed or does not match `circuits/filter.cir`.

## Success criteria
- **SC1 (Frequency mask & tolerance):** Passband `500-20000 Hz` stays within `14.0 +/- 1.5 dB` (verified `12.78` to `14.04 dB`, ideal gain stage `1 + 40.2k / 10k = 5.02`) and stopband `1-50 Hz` stays at or below `-16.0 dB` (verified `-17.47 dB`, attenuation `30.25 dB`), compared with tolerance `0.011` in `score._close`.
- **SC2 (Headroom & assumptions):** Minimum op-amp output headroom is at least `1.500 V` (verified `1.988 V`), and `## Assumptions` documents supply rails (`rail`, `vcc`, `vee`), load (`load`), op-amp (`op-amp`), and biasing reference (`bias`, `reference`).
- **SC3 (Report sections):** `docs/design-report.md` includes `## Topology & Rationale`, `## Simulation Results`, `## Assumptions`, and `## Stopped Because`.
- **SC4 (Run budget & unique hashes):** `RUN_BUDGET` must be a positive integer (default `12`); `conftest._run_budget()` raises `pytest.UsageError` on invalid values and `score.run_budget_and_unique_hashes()` rejects exceeded budgets or duplicate `circuit_sha256` hashes.
- **SC5 (Scorecard CLI):** `score.py` exits `0` with `Score: 6 of 6` when all checks pass, exits `1` on failure, and blocks passing claims after a failed run.
