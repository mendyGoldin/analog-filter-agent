import math
import re
import subprocess
from pathlib import Path

CIRCUIT_FILE = Path("circuits/rc_lowpass.cir")
E12_MANTISSAS = [1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2]
SPICE_SUFFIXES = {
    "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3,
    "k": 1e3, "meg": 1e6, "g": 1e9,
}


def parse_spice_value(token: str) -> float:
    token = token.strip().lower()
    for suffix, mult in sorted(SPICE_SUFFIXES.items(), key=lambda x: -len(x[0])):
        if token.endswith(suffix):
            return float(token[: -len(suffix)]) * mult
    return float(token)


def is_e12(value: float) -> bool:
    if value <= 0:
        return False
    exponent = math.floor(math.log10(value))
    mantissa = round(value / (10 ** exponent), 2)
    return any(math.isclose(mantissa, m, rel_tol=1e-2) for m in E12_MANTISSAS)


def test_netlist_exists_and_uses_e12():
    assert CIRCUIT_FILE.exists(), f"Missing netlist: {CIRCUIT_FILE}"
    lines = CIRCUIT_FILE.read_text().splitlines()
    components = [
        line.split() for line in lines
        if line.strip() and line.strip()[0].upper() in ("R", "C")
    ]
    assert len(components) >= 2, "Expected at least one resistor and one capacitor"
    for parts in components:
        val = parse_spice_value(parts[3])
        assert is_e12(val), f"Component {parts[0]} value {parts[3]} is not in E12 series"


def test_ngspice_cutoff_frequency():
    assert CIRCUIT_FILE.exists(), f"Missing netlist: {CIRCUIT_FILE}"
    result = subprocess.run(
        ["ngspice", "-b", str(CIRCUIT_FILE)],
        capture_output=True, text=True, check=True,
    )
    match = re.search(r"f_3db\s*=\s*([0-9.eE+-]+)", result.stdout, re.IGNORECASE)
    assert match, f"Could not find 'f_3db = <value>' in ngspice output:\n{result.stdout}"
    f_3db = float(match.group(1))
    assert 950.0 <= f_3db <= 1050.0, f"Cutoff {f_3db:.1f} Hz outside 1000 Hz +/- 5%"
