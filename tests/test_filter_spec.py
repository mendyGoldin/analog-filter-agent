import bisect
import json
import math
import re
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC_FILE = ROOT / "spec.json"
CIRCUIT_FILE = ROOT / "circuits/filter.cir"
TRACES_DIR = ROOT / "reports/traces"
E12_MANTISSAS = (1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2)
SPICE_SUFFIXES = {
    "meg": 1e6,
    "t": 1e12,
    "g": 1e9,
    "k": 1e3,
    "m": 1e-3,
    "u": 1e-6,
    "n": 1e-9,
    "p": 1e-12,
    "f": 1e-15,
}
FILTER_TYPES = {"lp", "hp", "bp", "bs", "notch"}


def parse_spice_value(raw: str) -> float:
    value = raw.strip().lower()
    for suffix, multiplier in sorted(SPICE_SUFFIXES.items(), key=lambda item: -len(item[0])):
        if value.endswith(suffix):
            return float(value[: -len(suffix)]) * multiplier
    return float(value)


def is_e12(value: float) -> bool:
    if value <= 0 or not math.isfinite(value):
        return False
    exponent = math.floor(math.log10(value))
    mantissa = value / (10**exponent)
    if mantissa >= 9.5:
        mantissa /= 10
    return any(abs(mantissa - candidate) / candidate < 0.02 for candidate in E12_MANTISSAS)


def validate_netlist_e12(circuit_text: str) -> None:
    in_subcircuit = False
    for line in circuit_text.splitlines():
        statement = line.split(";", 1)[0].strip()
        if not statement or statement.startswith("*"):
            continue
        lowered = statement.lower()
        if lowered.startswith(".subckt"):
            in_subcircuit = True
            continue
        if lowered.startswith(".ends"):
            in_subcircuit = False
            continue
        if in_subcircuit or lowered.startswith("."):
            continue
        parts = statement.split()
        if len(parts) >= 4 and parts[0][0].upper() in {"R", "C"}:
            value = parse_spice_value(parts[3])
            assert is_e12(value), (
                f"{parts[0]}={parts[3]} ({value:g} ohms/farads) is not an E12 value"
            )


def get_model_definition(spec: dict) -> tuple[str, str, list[str], Path]:
    model = spec["opamp_model"]
    assert isinstance(model, dict), "opamp_model must specify library and name."
    library_relative = Path(model["library"])
    library = (ROOT / library_relative).resolve()
    assert ROOT / "models" in library.parents, "Op-amp library must be inside models/."
    assert library.is_file(), f"Op-amp model library not found: {library_relative}"
    name = str(model["name"])
    library_text = library.read_text(encoding="utf-8")
    definition = re.search(
        rf"(?im)^\s*\.subckt\s+{re.escape(name)}\s+(.+)$", library_text
    )
    assert definition, f".subckt {name} is missing from {library_relative}"
    pins = definition.group(1).split()
    assert "VCC" in (pin.upper() for pin in pins), f"{name} must expose a VCC pin."
    assert "VEE" in (pin.upper() for pin in pins), f"{name} must expose a VEE pin."
    assert "OUT" in (pin.upper() for pin in pins), f"{name} must expose an OUT pin."
    return name, library_relative.as_posix(), pins, library


def find_opamp_connections(circuit_text: str, model_name: str, pins: list[str]) -> list[dict]:
    pin_indexes = {pin.upper(): index for index, pin in enumerate(pins)}
    connections = []
    for line in circuit_text.splitlines():
        statement = line.split(";", 1)[0].strip()
        if not statement or statement.startswith("*"):
            continue
        parts = statement.split()
        if parts[0][0].upper() != "X" or parts[-1].casefold() != model_name.casefold():
            continue
        nodes = parts[1:-1]
        assert len(nodes) == len(pins), f"{parts[0]} has the wrong number of {model_name} pins."
        connections.append(
            {
                "instance": parts[0],
                "output": nodes[pin_indexes["OUT"]],
                "vcc": nodes[pin_indexes["VCC"]],
                "vee": nodes[pin_indexes["VEE"]],
            }
        )
    assert connections, f"No {model_name} instance found in {CIRCUIT_FILE.relative_to(ROOT)}."
    return connections


def validate_model_include(circuit_text: str, library_relative: str) -> None:
    includes = re.findall(r"(?im)^\s*\.include\s+[\"']?([^\"'\s]+)", circuit_text)
    assert library_relative in includes, (
        f"{CIRCUIT_FILE.relative_to(ROOT)} must include {library_relative}."
    )


def validate_load(circuit_text: str, load_ohms: float) -> None:
    for line in circuit_text.splitlines():
        statement = line.split(";", 1)[0].strip()
        if not statement or statement.startswith("*"):
            continue
        parts = statement.split()
        if len(parts) >= 4 and parts[0][0].upper() == "R":
            if {parts[1].casefold(), parts[2].casefold()} == {"out", "0"}:
                actual = parse_spice_value(parts[3])
                assert math.isclose(actual, load_ohms, rel_tol=0.01), (
                    f"Output load {actual:g} ohms does not match spec load {load_ohms:g} ohms."
                )
                return
    raise AssertionError(f"No resistor load of {load_ohms:g} ohms found on output 'out'.")


def validate_spec(spec: dict) -> None:
    assert spec.get("filter_type") in FILTER_TYPES, (
        f"filter_type must be one of {sorted(FILTER_TYPES)}."
    )
    rails = spec["rails"]
    assert float(rails["vcc"]) > float(rails["vee"]), "vcc must be greater than vee."
    assert float(spec["load_ohms"]) > 0, "load_ohms must be positive."
    bands = spec["bands"]
    assert isinstance(bands, list) and bands, "bands must be a non-empty list."
    for band in bands:
        assert band.get("type") in {"passband", "stopband"}
        start, stop = float(band["f_start"]), float(band["f_stop"])
        assert 0 < start < stop, f"Invalid frequency region: {band}"
        if band["type"] == "passband":
            assert float(band["tolerance_db"]) > 0
            float(band["target_gain_db"])
        else:
            float(band["max_gain_db"])
    for constraint in spec.get("phase_constraints", []):
        assert float(constraint["freq"]) > 0
        assert float(constraint["tolerance_deg"]) > 0
        float(constraint["target_deg"])


def next_trace_number() -> int:
    existing = [
        int(path.stem.split("_")[1])
        for path in TRACES_DIR.glob("iter_*.json")
        if path.stem.split("_")[-1].isdigit()
    ]
    return max(existing, default=0) + 1


def build_simulation_deck(
    circuit_text: str,
    output_nodes: list[str],
    f_start: float,
    f_stop: float,
    gain_file: Path,
    phase_file: Path,
) -> str:
    raw = re.sub(r"(?ims)^\s*\.control\b.*?^\s*\.endc\b\s*", "", circuit_text)
    raw = re.sub(r"(?im)^\s*\.end\s*$", "", raw).rstrip()
    print_nodes = sorted(
        {
            node
            for connection in output_nodes
            for node in (connection["output"], connection["vcc"], connection["vee"])
        }
    )
    control = [
        ".control",
        "set noaskquit",
        "op",
        *[f"print v({node})" for node in print_nodes],
        f"ac dec 400 {f_start:.12g} {f_stop:.12g}",
        f"wrdata {gain_file} vdb(out)",
        f"wrdata {phase_file} vp(out)",
        "quit",
        ".endc",
        ".end",
    ]
    return f"{raw}\n\n" + "\n".join(control) + "\n"


def parse_printed_voltages(output: str) -> dict[str, float]:
    return {
        name.casefold(): float(value)
        for name, value in re.findall(
            r"(?im)^\s*v\(([^)]+)\)\s*=\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)",
            output,
        )
    }


def read_wrdata(path: Path) -> list[tuple[float, float]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if len(fields) >= 2:
            try:
                rows.append((float(fields[0]), float(fields[1])))
            except ValueError:
                continue
    assert rows, f"No AC data was written to {path}."
    return rows


def wrapped_phase_difference(actual: float, target: float) -> float:
    return (actual - target + 180.0) % 360.0 - 180.0


def interpolate(points: list[tuple[float, float]], frequency: float, phase: bool = False) -> float:
    frequencies = [point[0] for point in points]
    index = bisect.bisect_left(frequencies, frequency)
    if index < len(points) and math.isclose(points[index][0], frequency, rel_tol=1e-12):
        return points[index][1]
    assert 0 < index < len(points), f"Frequency {frequency:g} Hz is outside AC data."
    f0, y0 = points[index - 1]
    f1, y1 = points[index]
    ratio = (math.log(frequency) - math.log(f0)) / (math.log(f1) - math.log(f0))
    delta = wrapped_phase_difference(y1, y0) if phase else y1 - y0
    return y0 + ratio * delta


def region_points(
    points: list[tuple[float, float]], start: float, stop: float, phase: bool = False
) -> list[tuple[float, float]]:
    values = [(start, interpolate(points, start, phase))]
    values.extend(point for point in points if start < point[0] < stop)
    values.append((stop, interpolate(points, stop, phase)))
    return values


def run_ngspice(circuit: str, deck_path: Path) -> tuple[str, Path, Path]:
    spec = json.loads(SPEC_FILE.read_text(encoding="utf-8"))
    frequencies = [
        frequency
        for band in spec["bands"]
        for frequency in (float(band["f_start"]), float(band["f_stop"]))
    ]
    frequencies.extend(
        float(constraint["freq"]) for constraint in spec.get("phase_constraints", [])
    )
    min_frequency = min(frequencies)
    max_frequency = max(frequencies)
    output_nodes = find_opamp_connections(
        circuit, spec["opamp_model"]["name"], get_model_definition(spec)[2]
    )
    gain_file = deck_path.with_suffix(".gain.dat")
    phase_file = deck_path.with_suffix(".phase.dat")
    deck_path.write_text(
        build_simulation_deck(
            circuit, output_nodes, min_frequency, max_frequency, gain_file, phase_file
        ),
        encoding="utf-8",
    )
    result = subprocess.run(
        ["ngspice", "-b", str(deck_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    output = result.stdout + "\n" + result.stderr
    assert result.returncode == 0, output
    assert not re.search(r"(?im)^\s*error\b", output), output
    return output, gain_file, phase_file


def test_universal_frequency_mask_contract() -> None:
    spec = json.loads(SPEC_FILE.read_text(encoding="utf-8"))
    validate_spec(spec)
    circuit = CIRCUIT_FILE.read_text(encoding="utf-8")
    validate_netlist_e12(circuit)

    model_name, library_relative, pins, _ = get_model_definition(spec)
    validate_model_include(circuit, library_relative)
    connections = find_opamp_connections(circuit, model_name, pins)
    validate_load(circuit, float(spec["load_ohms"]))

    TRACES_DIR.mkdir(parents=True, exist_ok=True)
    iteration = next_trace_number()
    deck_path = TRACES_DIR / f"iter_{iteration}.cir"
    gain_file = deck_path.with_suffix(".gain.dat")
    phase_file = deck_path.with_suffix(".phase.dat")
    trace = {
        "iteration": iteration,
        "filter_type": spec["filter_type"],
        "circuit": str(CIRCUIT_FILE.relative_to(ROOT)),
        "opamp_model": spec["opamp_model"],
        "operating_point": {},
        "bands": [],
        "phase_constraints": [],
        "error_score": None,
        "passed": False,
        "failure_reason": "",
    }
    failure_reason = ""

    try:
        output, gain_file, phase_file = run_ngspice(circuit, deck_path)
        voltages = parse_printed_voltages(output)
        trace["operating_point"] = voltages

        rails = spec["rails"]
        for connection in connections:
            output_voltage = voltages[connection["output"].casefold()]
            vcc = voltages[connection["vcc"].casefold()]
            vee = voltages[connection["vee"].casefold()]
            upper_headroom = vcc - output_voltage
            lower_headroom = output_voltage - vee
            trace["operating_point"][connection["instance"]] = {
                "output_node": connection["output"],
                "output_voltage": output_voltage,
                "vcc": vcc,
                "vee": vee,
                "upper_headroom": upper_headroom,
                "lower_headroom": lower_headroom,
            }
            assert math.isclose(vcc, float(rails["vcc"]), abs_tol=0.01)
            assert math.isclose(vee, float(rails["vee"]), abs_tol=0.01)
            assert upper_headroom >= 1.5, (
                f"{connection['instance']} output is only {upper_headroom:.3f} V below VCC."
            )
            assert lower_headroom >= 1.5, (
                f"{connection['instance']} output is only {lower_headroom:.3f} V above VEE."
            )

        gain_points = read_wrdata(gain_file)
        phase_points = [
            (frequency, math.degrees(phase))
            for frequency, phase in read_wrdata(phase_file)
        ]
        assert len(gain_points) == len(phase_points)
        assert all(
            math.isclose(gain_f, phase_f, rel_tol=1e-9)
            for (gain_f, _), (phase_f, _) in zip(gain_points, phase_points)
        ), "Gain and phase AC traces use different frequency grids."

        error_terms = []
        for band in spec["bands"]:
            start = float(band["f_start"])
            stop = float(band["f_stop"])
            samples = region_points(gain_points, start, stop)
            if band["type"] == "passband":
                target = float(band["target_gain_db"])
                tolerance = float(band["tolerance_db"])
                local_score = max(abs(gain - target) / tolerance for _, gain in samples)
                result = {
                    "type": "passband",
                    "f_start": start,
                    "f_stop": stop,
                    "target_gain_db": target,
                    "tolerance_db": tolerance,
                    "measured_min_db": min(gain for _, gain in samples),
                    "measured_max_db": max(gain for _, gain in samples),
                    "error_score": local_score,
                }
            else:
                maximum = float(band["max_gain_db"])
                measured_max = max(gain for _, gain in samples)
                excess = max(0.0, measured_max - maximum)
                local_score = 0.0 if excess == 0.0 else 1.0 + excess
                result = {
                    "type": "stopband",
                    "f_start": start,
                    "f_stop": stop,
                    "max_gain_db": maximum,
                    "measured_max_db": measured_max,
                    "error_score": local_score,
                }
            trace["bands"].append(result)
            error_terms.append(local_score)

        for constraint in spec.get("phase_constraints", []):
            frequency = float(constraint["freq"])
            phase = interpolate(phase_points, frequency, phase=True)
            target = float(constraint["target_deg"])
            tolerance = float(constraint["tolerance_deg"])
            error = abs(wrapped_phase_difference(phase, target))
            local_score = error / tolerance
            trace["phase_constraints"].append(
                {
                    "freq": frequency,
                    "target_deg": target,
                    "measured_deg": phase,
                    "tolerance_deg": tolerance,
                    "error_score": local_score,
                }
            )
            error_terms.append(local_score)

        error_score = max(error_terms, default=0.0)
        trace["error_score"] = error_score
        assert error_score <= 1.0, (
            f"Frequency-mask error_score={error_score:.3f} exceeds 1.0; "
            f"bands={trace['bands']}, phase={trace['phase_constraints']}"
        )
        trace["passed"] = True
    except AssertionError as error:
        failure_reason = str(error)
        raise
    finally:
        trace["failure_reason"] = failure_reason
        (TRACES_DIR / f"iter_{iteration}.json").write_text(
            json.dumps(trace, indent=2), encoding="utf-8"
        )
