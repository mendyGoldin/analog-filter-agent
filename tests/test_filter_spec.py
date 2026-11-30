import json
import math
import re
import subprocess
import sys
from pathlib import Path

CIRCUIT = Path("circuits/rc_lowpass.cir")
SPEC = Path("spec.json")
TRACES_DIR = Path("reports/traces")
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


def inject_wrdata(netlist: str, dat_path: Path) -> str:
    lines = []
    injected = False
    for line in netlist.splitlines():
        lines.append(line)
        if not injected and line.strip().lower().startswith("ac "):
            lines.append(f"wrdata {dat_path.as_posix()} vdb(out)")
            injected = True
    return "\n".join(lines) + "\n"


def save_iteration_telemetry(
    raw_text: str,
    bode_file: Path,
    metrics: dict,
    passed: bool,
    failure_reason: str,
) -> None:
    TRACES_DIR.mkdir(parents=True, exist_ok=True)
    existing = sorted(TRACES_DIR.glob("iter_*.json"))
    idx = len(existing) + 1

    cir_snap = TRACES_DIR / f"iter_{idx}.cir"
    cir_snap.write_text(raw_text, encoding="utf-8")

    bode_snap = TRACES_DIR / f"bode_{idx}.dat"
    if bode_file.exists():
        bode_snap.write_text(bode_file.read_text(encoding="utf-8"), encoding="utf-8")

    record = {
        "iteration": idx,
        "cir_file": str(cir_snap),
        "bode_file": str(bode_snap) if bode_snap.exists() else "",
        "metrics": metrics,
        "passed": passed,
        "failure_reason": failure_reason,
    }
    (TRACES_DIR / f"iter_{idx}.json").write_text(json.dumps(record, indent=2), encoding="utf-8")

    # Auto-regenerate HTML report on every pytest run
    render_script = Path("scripts/render_trace.py")
    if render_script.exists():
        subprocess.run([sys.executable, str(render_script)], check=False)


def test_universal_filter_contract():
    assert SPEC.exists(), "Missing spec.json generated from user prompt"
    assert CIRCUIT.exists(), "Missing circuits/rc_lowpass.cir"

    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    target_hz = float(spec["target_hz"])
    tol_pct = float(spec.get("tolerance_pct", 5.0))
    req_gain_db = spec.get("gain_db")
    raw_text = CIRCUIT.read_text(encoding="utf-8")

    TRACES_DIR.mkdir(parents=True, exist_ok=True)
    tmp_cir = TRACES_DIR / "_tmp_sim.cir"
    tmp_bode = TRACES_DIR / "_tmp_bode.dat"
    if tmp_bode.exists():
        tmp_bode.unlink()
    tmp_cir.write_text(inject_wrdata(raw_text, tmp_bode), encoding="utf-8")

    metrics = {}
    try:
        # 1. Static netlist checks (E12 + non-ideal op-amp)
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

        # 2. Run ngspice simulation
        res = subprocess.run(["ngspice", "-b", str(tmp_cir)], capture_output=True, text=True, check=True)
        out = res.stdout + "\n" + res.stderr

        m_f = re.search(r"f_3db\s*=\s*([0-9.eE+-]+)", out, re.IGNORECASE)
        assert m_f, "ngspice output must print 'f_3db = <value>' via .meas"
        f_3db = float(m_f.group(1))
        metrics["f_3db"] = f_3db

        m_g = re.search(r"vdb_pass\s*=\s*([0-9.eE+-]+)", out, re.IGNORECASE)
        if m_g:
            metrics["vdb_pass"] = float(m_g.group(1))
        m_pk = re.search(r"vdb_peak\s*=\s*([0-9.eE+-]+)", out, re.IGNORECASE)
        if m_pk:
            metrics["vdb_peak"] = float(m_pk.group(1))
        m_db = re.search(r"vdb_stop\s*=\s*([0-9.eE+-]+)", out, re.IGNORECASE)
        if m_db:
            metrics["vdb_stop"] = float(m_db.group(1))

        # 3. Verify specs
        low, high = target_hz * (1 - tol_pct / 100.0), target_hz * (1 + tol_pct / 100.0)
        assert low <= f_3db <= high, f"f_3db={f_3db:.2f} Hz out of [{low:.1f}, {high:.1f}] Hz spec"

        if req_gain_db is not None:
            assert "vdb_pass" in metrics, "ngspice output must print 'vdb_pass = <dB>' via .meas"
            target_g = float(req_gain_db)
            assert abs(metrics["vdb_pass"] - target_g) <= 0.5, (
                f"Passband gain {metrics['vdb_pass']:.2f} dB out of {target_g:.2f} +/- 0.5 dB"
            )
            assert "vdb_peak" in metrics, "ngspice output must print 'vdb_peak = <dB>' via .meas"
            assert metrics["vdb_peak"] <= metrics["vdb_pass"] + 1.0, (
                f"Excessive passband peaking: peak={metrics['vdb_peak']:.2f} dB vs pass={metrics['vdb_pass']:.2f} dB"
            )

        if spec.get("min_atten_db") is not None:
            assert "vdb_stop" in metrics, "ngspice output must print 'vdb_stop = <dB>' at stopband_hz via .meas"
            req_db = float(req_gain_db or 0.0) - abs(float(spec["min_atten_db"]))
            assert metrics["vdb_stop"] <= req_db, (
                f"Stopband gain {metrics['vdb_stop']:.2f} dB failed requirement <= {req_db:.2f} dB"
            )

        save_iteration_telemetry(raw_text, tmp_bode, metrics, passed=True, failure_reason="")
    except AssertionError as exc:
        save_iteration_telemetry(raw_text, tmp_bode, metrics, passed=False, failure_reason=str(exc))
        raise
