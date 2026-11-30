# Analog Filter Design Glossary

**cutoff frequency ($f_{-3\text{dB}}$)**
The frequency at which the filter magnitude response drops by 3 dB relative to the passband gain.
_Avoid_: corner, break frequency, knee

**natural frequency ($f_0$)**
The undamped resonant frequency of a second-order stage ($f_0 = \frac{1}{2\pi\sqrt{R_1 R_2 C_1 C_2}}$). Equal to $f_{-3\text{dB}}$ only for a Butterworth ($Q = 0.707$) response.
_Avoid_: center frequency (for low-pass/high-pass), cutoff (when $Q \neq 0.707$)

**quality factor ($Q$)**
Dimensionless damping parameter governing peaking near $f_0$ ($Q = \frac{1}{2\zeta}$).
_Avoid_: sharpness, resonance factor

**passband gain ($A_0$)**
The DC or flat-band voltage gain in V/V or dB ($20\log_{10}|V_{\text{out}}/V_{\text{in}}|$).
_Avoid_: amplification, volume

**stopband attenuation ($A_{\text{stop}}$)**
Minimum rejection in dB at or beyond the stopband edge frequency $f_{\text{stop}}$.
_Avoid_: drop, loss