---
name: e12-verify
description: Universal frequency-mask extraction, `.op`/`.ac` verification, E12 validation, and concise test reporting.
---

# Universal Frequency-Mask Verification

## Specification and artifacts
- Translate the request into `spec.json` with:
  - `filter_type`: `lp`, `hp`, `bp`, `bs`, or `notch`.
  - `rails`: numeric `vcc` and `vee`.
  - `load_ohms` and `opamp_model` (library path under `models/` and subcircuit name).
  - `bands`: regions with `type`, `f_start`, and `f_stop`. Passbands also require `target_gain_db` and `tolerance_db`; stopbands require `max_gain_db`.
  - Optional `phase_constraints`: `freq`, `target_deg`, and `tolerance_deg`.
- Preserve existing reports and user files. Do not clear trace directories or replace the circuit as a startup ritual; update the spec and netlist deliberately.
  - Keep simulation traces as machine-readable data.

## Circuit checks
- Save the netlist as `circuits/filter.cir`. Instantiate the selected `.subckt` from `models/opamps.lib`; use `models/diodes.lib` when diode models are needed.
- Include paths may resolve as `.include "models/opamps.lib"` / `.include "models/diodes.lib"` from the repository root, or `.include "../models/opamps.lib"` / `.include "../models/diodes.lib"` from `circuits/`. Confirm each referenced subcircuit or diode model exists.
- Run `.op` and check every instantiated op-amp output against its supply pins: output must remain at least 1.5 V from both `vcc` and `vee`. For single-supply designs, include and bias the signal path appropriately (for example, a virtual-ground divider) rather than accepting a clipped operating point.
- Run `.ac` over every band and phase-constraint frequency. Check `vdb(out)` throughout each band, interpolating at band edges as needed. Check `vp(out)` against phase targets in degrees; convert from radians if required by the simulator's output.
- Compute a unified `error_score` from normalized passband gain error, stopband-limit violations, and phase error. A passing result must satisfy every mask constraint (`error_score <= 1`).
- Validate each physical resistor and capacitor outside `.subckt` as E12. A desired value may use one E12 part or a two-part E12 series/parallel combination; validate each part in that combination. Accept the op-amp and diode library include paths described above.

## Running and reporting
- Simulate and verify exclusively with `uv run pytest`; never call `ngspice` directly in the shell. Run the relevant tests after circuit or verification changes.
- Preserve test failures and simulator errors explicitly; do not convert them into success-shaped defaults.
- After pytest passes, provide a concise terminal summary with measured passband and stopband results versus their limits, phase measurements versus constraints, DC rail headroom, the chosen topology and op-amp rationale, and the path `circuits/filter.cir`.
