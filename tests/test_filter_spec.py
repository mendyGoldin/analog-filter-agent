import json
import math
import re
import subprocess
from pathlib import Path
import pytest

SPEC_FILE = Path("spec.json")
CIR_CANDIDATES = [Path("circuits/filter.cir"), Path("circuits/rc_lowpass.cir")]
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
    return any(abs(mantissa - m) / m < 0.02 for m in E12_MANTISSAS)


def get_active_cir() -> Path:
    for p in CIR_CANDIDATES:
        if p.exists():
            return p
    return CIR_CANDIDATES[0]


def validate_netlist_e12(cir_path: Path) -> None:
    raw = cir_path.read_text(encoding="utf-8")
    in_subckt = False
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith(("*", ";")):
            continue
        low = s.lower()
        if low.startswith(".subckt"):
            in_subckt = True
            continue
        if low.startswith(".ends"):
            in_subckt = False
            continue
        if in_subckt or low.startswith("."):
            continue
        parts = s.split()
        if len(parts) >= 4 and parts[0][0].upper() in ("R", "C"):
            val = parse_spice_value(parts[3])
            assert is_e12(val), f"Component {parts[0]}={parts[3]} ({val}) is not in the E12 series!"


def parse_meas(stdout: str) -> dict:
    metrics = {}
    for key in ("vdb_pass", "f_3db", "vdb_peak", "vdb_stop"):
        m = re.search(rf"{key}\s*=\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)", stdout, re.IGNORECASE)
        if m:
            metrics[key] = float(m.group(1))
    return metrics


def run_ngspice_with_telemetry(cir_path: Path) -> tuple[dict, Path]:
    TRACES_DIR.mkdir(parents=True, exist_ok=True)
    existing = sorted(TRACES_DIR.glob("iter_*.json"), key=lambda p: int(p.stem.split("_")[1]))
    iter_num = (int(existing[-1].stem.split("_")[1]) + 1) if existing else 1

    bode_dat = TRACES_DIR / f"iter_{iter_num}.dat"
    raw = cir_path.read_text(encoding="utf-8")

    # Inject wrdata before any 'quit' / '.endc' to capture full Bode response
    import re
    netlist = re.sub(r'(?im)^\s*quit\s*$', '', netlist)
    wr_line = f"wrdata {bode_dat.as_posix()} vdb(out)\nquit\n"
    if ".endc" in raw.lower():
        patched = re.sub(r"(\.endc)", wr_line + r"\1", raw, count=1, flags=re.IGNORECASE)
    else:
        patched = raw + f"\n.control\nac dec 200 10 10meg\n{wr_line}.endc\n"

    tmp_cir = TRACES_DIR / f"iter_{iter_num}.cir"
    tmp_cir.write_text(patched, encoding="utf-8")

    proc = subprocess.run(["ngspice", "-b", str(tmp_cir)], capture_output=True, text=True, timeout=20)
    combined = proc.stdout + "\n" + proc.stderr
    metrics = parse_meas(combined)
    return metrics, iter_num, tmp_cir, bode_dat


def test_universal_filter_contract() -> None:
    assert SPEC_FILE.exists(), "spec.json must be created before running verification."
    spec = json.loads(SPEC_FILE.read_text(encoding="utf-8"))

    cir_path = get_active_cir()
    assert cir_path.exists(), f"Circuit netlist not found at {cir_path}"

    validate_netlist_e12(cir_path)
    metrics, iter_num, saved_cir, bode_dat = run_ngspice_with_telemetry(cir_path)

    filter_type = spec.get("filter_type", "lowpass").lower()
    target_hz = float(spec["target_hz"])
    tol_pct = float(spec.get("tolerance_pct", 5.0))
    gain_db = float(spec.get("gain_db", 0.0))
    stopband_hz = spec.get("stopband_hz")
    min_atten_db = spec.get("min_atten_db")

    failure_reason = ""
    try:
        assert "f_3db" in metrics, "ngspice output must print 'f_3db = <value>' via .meas"
        f_sim = metrics["f_3db"]
        f_min = target_hz * (1.0 - tol_pct / 100.0)
        f_max = target_hz * (1.0 + tol_pct / 100.0)
        assert f_min <= f_sim <= f_max, f"f_3db={f_sim:.2f} Hz out of [{f_min:.1f}, {f_max:.1f}] Hz spec"

        if "vdb_pass" in metrics:
            assert abs(metrics["vdb_pass"] - gain_db) <= 0.5, (
                f"Passband gain {metrics['vdb_pass']:.2f} dB outside {gain_db} +/- 0.5 dB"
            )

        if "vdb_peak" in metrics and "vdb_pass" in metrics:
            ripple = metrics["vdb_peak"] - metrics["vdb_pass"]
            assert ripple <= 1.0, f"Passband ripple {ripple:.2f} dB exceeds 1.0 dB limit"

        if stopband_hz is not None and min_atten_db is not None:
            sb_hz = float(stopband_hz)
            if filter_type == "highpass":
                assert sb_hz < target_hz, f"High-pass stopband_hz ({sb_hz}) must be below target_hz ({target_hz})"
            else:
                assert sb_hz > target_hz, f"Low-pass stopband_hz ({sb_hz}) must be above target_hz ({target_hz})"

            assert "vdb_stop" in metrics and "vdb_pass" in metrics, "Missing vdb_stop measurement for stopband check"
            atten = metrics["vdb_pass"] - metrics["vdb_stop"]
            assert atten >= float(min_atten_db), (
                f"Stopband attenuation {atten:.2f} dB at {sb_hz} Hz below required {min_atten_db} dB"
            )
    except AssertionError as exc:
        failure_reason = str(exc)
        raise
    finally:
        trace_rec = {
            "iteration": iter_num,
            "filter_type": filter_type,
            "cir_file": str(saved_cir),
            "bode_file": str(bode_dat),
            "metrics": metrics,
            "passed": failure_reason == "",
            "failure_reason": failure_reason,
        }
        (TRACES_DIR / f"iter_{iter_num}.json").write_text(json.dumps(trace_rec, indent=2), encoding="utf-8")
        subprocess.run(["python3", "scripts/render_trace.py"], check=False)
