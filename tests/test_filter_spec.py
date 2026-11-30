import json
import math
import re
import subprocess
from pathlib import Path

CIRCUIT = Path("circuits/rc_lowpass.cir")
SPEC = Path("spec.json")
E12_MANTISSAS = [1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2]
SUFFIXES = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "meg": 1e6}


def parse_spice_value(raw: str) -> float:
    s = raw.strip().lower()
    for suf, mult in sorted(SUFFIXES.items(), key=lambda x: -len(x[0])):
        if s.endswith(suf):
            return float(s[: -len(suf)]) * mult
    return float(s)


def is_e12(val: float) -> bool:
    if val <= 0:
        return False
    exp = math.floor(math.log10(val))
    mantissa = val / (10 ** exp)
    if mantissa >= 9.5:
        mantissa /= 10.0
    return any(abs(mantissa - m) / m < 0.015 for m in E12_MANTISSAS)


def test_universal_filter_contract():
    assert SPEC.exists(), "Missing spec.json generated from user prompt"
    assert CIRCUIT.exists(), "Missing circuits/rc_lowpass.cir"

    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    target_hz = float(spec["target_hz"])
    tol_pct = float(spec.get("tolerance_pct", 5.0))
    req_gain_db = spec.get("gain_db")

    raw_text = CIRCUIT.read_text(encoding="utf-8")
    in_subckt = False
    has_subckt_amp = False
    has_bare_ideal_e = False

    for line in raw_text.splitlines():
        s = line.strip()
        if not s or s.startswith(("*", ";")):
            continue
        low_s = s.lower()
        if low_s.startswith(".subckt"):
            in_subckt = True
            continue
        if low_s.startswith(".ends"):
            in_subckt = False
            continue
        if low_s.startswith("."):
            continue

        parts = s.split()
        prefix = parts[0][0].upper()
        if not in_subckt:
            if prefix in ("R", "C") and len(parts) >= 4:
                val = parse_spice_value(parts[3])
                assert is_e12(val), f"Discrete component {parts[0]}={parts[3]} is NOT a valid E12 value"
            elif prefix == "X":
                has_subckt_amp = True
            elif prefix == "E":
                has_bare_ideal_e = True

    assert not has_bare_ideal_e, "Ideal VCVS op-amp (E-element) is forbidden; use a finite-GBW .subckt"
    if has_subckt_amp:
        assert "c_pole" in raw_text.lower() and "r_out" in raw_text.lower(), (
            "Op-amp subcircuit must model finite GBW (C_POLE) and finite Rout (R_OUT)"
        )
    if req_gain_db is not None and float(req_gain_db) > 0:
        assert has_subckt_amp, "Passband gain > 0 dB requires an active op-amp subcircuit (X_AMP)"

    res = subprocess.run(["ngspice", "-b", str(CIRCUIT)], capture_output=True, text=True, check=True)
    out = res.stdout + "\n" + res.stderr

    m_f = re.search(r"f_3db\s*=\s*([0-9.eE+-]+)", out, re.IGNORECASE)
    assert m_f, "ngspice output must print 'f_3db = <value>' via .meas"
    f_3db = float(m_f.group(1))
    low, high = target_hz * (1 - tol_pct / 100.0), target_hz * (1 + tol_pct / 100.0)
    assert low <= f_3db <= high, f"f_3db={f_3db:.2f} Hz out of [{low:.1f}, {high:.1f}] Hz spec"

    if req_gain_db is not None:
        m_g = re.search(r"vdb_pass\s*=\s*([0-9.eE+-]+)", out, re.IGNORECASE)
        assert m_g, "ngspice output must print 'vdb_pass = <dB>' in passband via .meas"
        vdb_pass = float(m_g.group(1))
        target_g = float(req_gain_db)
        assert abs(vdb_pass - target_g) <= 0.5, f"Passband gain {vdb_pass:.2f} dB out of {target_g:.2f} +/- 0.5 dB"

        m_pk = re.search(r"vdb_peak\s*=\s*([0-9.eE+-]+)", out, re.IGNORECASE)
        assert m_pk, "ngspice output must print 'vdb_peak = <dB>' via .meas"
        vdb_peak = float(m_pk.group(1))
        assert vdb_peak <= vdb_pass + 1.0, (
            f"Excessive passband peaking: peak={vdb_peak:.2f} dB vs passband={vdb_pass:.2f} dB (max +1.0 dB allowed)"
        )

    if spec.get("min_atten_db") is not None:
        m_db = re.search(r"vdb_stop\s*=\s*([0-9.eE+-]+)", out, re.IGNORECASE)
        assert m_db, "ngspice output must print 'vdb_stop = <dB>' at stopband_hz via .meas"
        vdb_stop = float(m_db.group(1))
        req_db = float(req_gain_db or 0.0) - abs(float(spec["min_atten_db"]))
        assert vdb_stop <= req_db, f"Stopband gain {vdb_stop:.2f} dB failed requirement <= {req_db:.2f} dB"
