---
name: filter-rules
description: Universal frequency-mask filter design with E12 components and realistic finite-GBW SPICE models.
---

# Universal Filter Design Rules

## Frequency-mask types
- `spec.json` uses `filter_type` values `lp`, `hp`, `bp`, `bs`, or `notch`.
- Use `bands` for any number of `passband` and `stopband` regions. Passbands define `target_gain_db` and `tolerance_db`; stopbands define `max_gain_db`. Optional phase requirements use `phase_constraints` entries with frequency and degree tolerance.
- Design to the complete mask, not just a nominal cutoff or center frequency. Account for the specified output load and finite op-amp response.

## Topology selection
- Choose a topology that meets the mask; there are no fixed schematic templates or stage-count restrictions.
- Suitable options include passive RC/CR sections, active Sallen-Key and MFB stages, cascaded sections, Twin-T or Fliege notch circuits, and other appropriate passive or active networks.
- A Band-Pass can combine high-pass and low-pass sections; a Band-Stop can combine low-pass and high-pass paths or use a notch topology. Select component values and buffering based on loading, gain, phase, and stopband requirements.
- Use a suitable bias network for single-supply operation. AC-coupled stages may require a divider-generated virtual ground; verify all op-amp outputs have at least 1.5 V headroom from both supply rails in `.op`.

## Components and models
- Every discrete resistor and capacitor outside `.subckt` must be an E12 value (`1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2` × $10^n$). A target value may also be realized by two E12 components in series or parallel; each physical component must itself be E12.
- Use finite-GBW models, never ideal op-amps. `models/opamps.lib` supplies `LM358` (about 1 MHz GBW, single-supply behavior and output limits) and `TL072` (about 3 MHz GBW, high input impedance and dual-rail output limits). Include the library in the netlist; paths such as `.include "models/opamps.lib"` or `.include "../models/opamps.lib"` are valid when they resolve to that repository file.
- Include `.include "models/diodes.lib"` or `.include "../models/diodes.lib"` when using its diode models.
- Consider finite GBW, input offset, input/output impedance, slew behavior when relevant, rail saturation, output loading, and DC bias during design and verification.

Save the selected netlist as `circuits/filter.cir`. Run simulations through `uv run pytest` only; never invoke `ngspice` directly from the shell.
