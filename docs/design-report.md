# Design Report: 5 V High-Pass Filter

## Topology & Rationale

The circuit in `circuits/filter.cir` is a third-order active high-pass filter made from three buffered first-order RC sections and a non-inverting gain stage referenced to `vref`. Each RC section uses 10 kOhm and 100 nF components. Buffering isolates the sections from one another; the final stage uses 39 kOhm + 1.2 kOhm feedback resistance and a 10 kOhm reference leg, for an ideal gain of `1 + 40.2k/10k = 5.02` (14.02 dB).

The LM358 was selected because the design uses a 5 V single supply and a 10 kOhm load. Its repository model includes finite gain-bandwidth (about 1 MHz), offset, output resistance, and output limits; this is more representative for this single-supply design than an ideal op-amp. All op-amp stages are included in the operating-point headroom check.

## Simulation Results

**Verification status: PASS.** The logged ngspice run satisfies the specified gain mask (`error_score = 0.8143`, limit 1.0).

- Passband 500-20000 Hz: measured gain 12.78 to 14.04 dB; target 14.00 +/- 1.50 dB.
- Stopband 1-50 Hz: measured maximum gain -17.47 dB; max_gain limit -16.00 dB; stopband attenuation 30.25 dB.
- Phase constraints: none specified.
- Minimum op-amp output headroom: 1.988 V; required minimum 1.500 V.
- Circuit SHA-256: `16e82f1418493e386e2b1af8469e10900e9f4efdd48d4001cf0c599bda6cf285`.
- Verification record: `runs/log.jsonl`; scorecard: `uv run python score.py`.

The stopband attenuation is reported as the minimum measured passband gain minus the maximum measured stopband gain, using the logged values before rounding.

### Hand calculation

The reference divider is 15 kOhm from 5 V to `vref_div` and 10 kOhm from `vref_div` to ground:

`Vref = 5 V * 10 kOhm / (15 kOhm + 10 kOhm) = 2.00 V`.

The divider's Thevenin resistance is `15 kOhm || 10 kOhm = 6 kOhm`; with the 100 uF reference capacitor its ideal RC time constant is 0.6 s. The LM358 follower buffers this reference for the filter stages and gain-stage feedback network.

For each buffered high-pass section, `R = 10 kOhm` and `C = 100 nF`, so its first-order cutoff is:

`fc,stage = 1 / (2 pi R C) = 1 / (2 pi * 10,000 * 100e-9) = 159.15 Hz`.

This is the cutoff frequency of each individual section, not the combined three-section response. For three identical, isolated first-order sections, the ideal combined -3 dB cutoff relative to the passband gain is `fc,stage / sqrt(2^(1/3) - 1)`, approximately 312 Hz. The recorded passband and stopband results come from the finite-GBW ngspice simulation rather than this idealized hand estimate.

## Assumptions

- **Supply rails:** 5.0 V at VCC and 0 V at VEE. The current task identifies this as the 5 V design; the rails are also explicit in `spec.json`.
- **Load resistance:** 10 kOhm from output to ground, taken from `spec.json` and `R_LOAD`.
- **Op-amp selection:** LM358, chosen for single-supply operation and checked with its finite-GBW repository model.
- **Biasing reference:** 2.00 V from the 15 kOhm / 10 kOhm divider, buffered by `X_REF`; this is the AC signal reference for the RC sections and gain stage.
- **Input:** small-signal AC analysis with `VIN` set to 1 V AC and 0 V DC, as defined in the circuit netlist.

## Stopped Because

The logged verification run passed every specified gain-mask and headroom criterion. No further circuit tuning runs were made; the run budget is 12 by default, with one run recorded for this design.
