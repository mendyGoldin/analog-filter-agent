#!/usr/bin/env python3
"""Deterministic, local E12-grid baseline for the frequency-mask benchmarks."""

from __future__ import annotations

import argparse
import bisect
import json
import math
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
BENCHMARKS = ROOT / "benchmarks"
MODELS = ROOT / "models/opamps.lib"
TEMP_NETLIST = ROOT / "baseline/tmp_baseline.cir"
E12 = (1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2)
E12_VALUES = tuple(
    mantissa * 10.0**exponent
    for exponent in range(-15, 16)
    for mantissa in E12
)
HEADROOM_MIN_V = 1.5


class SimulationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Candidate:
    resistance: float
    capacitance: float
    gain_feedback: float


@dataclass
class Result:
    opamp: str
    score: float | None
    min_headroom: float | None
    passed: bool
    failure_reason: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--spec", type=Path, help="run one benchmark specification")
    group.add_argument("--all", action="store_true", help="run every benchmarks/*.json")
    return parser.parse_args()


def load_models() -> list[tuple[str, list[str]]]:
    text = MODELS.read_text(encoding="utf-8")
    models = [
        (name, pins.split())
        for name, pins in re.findall(
            r"(?im)^\s*\.subckt\s+(\S+)\s+(.+)$", text
        )
    ]
    if not models:
        raise ValueError(f"No op-amp subcircuits found in {MODELS}.")
    for name, pins in models:
        required = {"INP", "INM", "VCC", "VEE", "OUT"}
        if not required.issubset({pin.upper() for pin in pins}):
            raise ValueError(f"{name} must expose INP, INM, VCC, VEE, and OUT.")
    return models


def nearest_e12(value: float) -> float:
    return min(E12_VALUES, key=lambda candidate: abs(math.log(candidate / value)))


def neighboring_e12(value: float) -> tuple[float, ...]:
    index = min(
        range(len(E12_VALUES)),
        key=lambda candidate: abs(math.log(E12_VALUES[candidate] / value)),
    )
    return E12_VALUES[max(0, index - 1) : index + 2]


def design_frequency(spec: dict[str, Any]) -> float:
    kind = spec["filter_type"]
    passbands = [band for band in spec["bands"] if band["type"] == "passband"]
    stopbands = [band for band in spec["bands"] if band["type"] == "stopband"]
    if kind in {"notch", "bs"}:
        if not stopbands:
            raise ValueError(f"{kind} requires a stopband.")
        return math.sqrt(
            float(stopbands[0]["f_start"]) * float(stopbands[0]["f_stop"])
        )
    if kind == "bp":
        band = passbands[0]
        return math.sqrt(float(band["f_start"]) * float(band["f_stop"]))
    if kind == "hp":
        return float(passbands[0]["f_start"])
    return float(passbands[0]["f_stop"])


def candidates(spec: dict[str, Any]) -> list[Candidate]:
    frequency = design_frequency(spec)
    nominal_r = 10_000.0
    nominal_c = 1.0 / (2.0 * math.pi * nominal_r * frequency)
    resistors = neighboring_e12(nominal_r)
    capacitors = neighboring_e12(nominal_c)
    target_gain = 10.0 ** (float(next(
        band["target_gain_db"]
        for band in spec["bands"]
        if band["type"] == "passband"
    )) / 20.0)
    if spec["filter_type"] == "lp":
        stage_product = math.prod(3.0 - 1.0 / q for q in (0.5411961, 1.306563))
    elif spec["filter_type"] == "bp":
        stage_product = 0.5
    else:
        stage_product = 1.0
    final_gain = target_gain / stage_product
    effective_load = 10_000.0 * float(spec["load_ohms"]) / (
        10_000.0 + float(spec["load_ohms"])
    )
    feedback_nominal = (
        effective_load * (1.0 / final_gain - 1.0)
        if final_gain < 1.0
        else (final_gain - 1.0) * 10_000.0
    )
    feedback_nominal = max(1.0, feedback_nominal)
    feedback_values = neighboring_e12(feedback_nominal)
    return [
        Candidate(resistance, capacitance, feedback)
        for resistance in resistors
        for capacitance in capacitors
        for feedback in feedback_values
    ]


def validate_spec(spec: dict[str, Any]) -> None:
    if spec.get("filter_type") not in {"lp", "hp", "bp", "bs", "notch"}:
        raise ValueError("filter_type must be lp, hp, bp, bs, or notch.")
    rails = spec["rails"]
    if float(rails["vcc"]) <= float(rails["vee"]):
        raise ValueError("vcc must be greater than vee.")
    if float(spec["load_ohms"]) <= 0:
        raise ValueError("load_ohms must be positive.")
    bands = spec["bands"]
    if not isinstance(bands, list) or not bands:
        raise ValueError("bands must be a non-empty list.")
    for band in bands:
        start, stop = float(band["f_start"]), float(band["f_stop"])
        if band["type"] not in {"passband", "stopband"} or not 0 < start < stop:
            raise ValueError(f"Invalid frequency band: {band}")
        if band["type"] == "passband":
            if float(band["tolerance_db"]) <= 0:
                raise ValueError("passband tolerance_db must be positive.")
            float(band["target_gain_db"])
        else:
            float(band["max_gain_db"])
    for constraint in spec.get("phase_constraints", []):
        if float(constraint["freq"]) <= 0 or float(constraint["tolerance_deg"]) <= 0:
            raise ValueError(f"Invalid phase constraint: {constraint}")
        float(constraint["target_deg"])


def opamp_node(instance: str, pin: str, model_pins: list[str], nodes: list[str]) -> str:
    try:
        index = [item.upper() for item in model_pins].index(pin)
    except ValueError as error:
        raise SimulationError(f"Model pin {pin} is missing.") from error
    return nodes[index]


def netlist(
    spec: dict[str, Any],
    model: str,
    pins: list[str],
    candidate: Candidate,
    candidate_index: int,
) -> tuple[str, list[dict[str, str]]]:
    rails = spec["rails"]
    vcc, vee = float(rails["vcc"]), float(rails["vee"])
    single_supply = math.isclose(vee, 0.0)
    reference = "vref" if single_supply else "0"
    r, c = candidate.resistance, candidate.capacitance
    frequency = design_frequency(spec)
    passband = next(band for band in spec["bands"] if band["type"] == "passband")
    target_gain = 10.0 ** (float(passband["target_gain_db"]) / 20.0)
    lines = [
        f"Deterministic baseline candidate {candidate_index}",
        '.include "models/opamps.lib"',
        f"VCC_SRC vcc 0 {vcc:g}",
        f"VEE_SRC vee 0 {vee:g}",
    ]
    if single_supply:
        lines.extend(
            (
                "R_REF_TOP vcc vref 10k",
                "R_REF_BOTTOM vref vee 10k",
                "C_REF vref vee 100u",
                "C_DECOUPLE vcc vee 100n",
            )
        )
    lines.append(f"VIN in {reference} DC 0 AC 1")
    connections: list[dict[str, str]] = []
    instance_number = 0

    def add_opamp(noninv: str, inv: str, output: str) -> None:
        nonlocal instance_number
        instance_number += 1
        nodes_by_pin = {
            "INP": noninv,
            "INM": inv,
            "VCC": "vcc",
            "VEE": "vee",
            "OUT": output,
        }
        nodes = [nodes_by_pin[pin.upper()] for pin in pins]
        name = f"XU{instance_number}"
        lines.append(f"{name} {' '.join(nodes)} {model}")
        connections.append(
            {
                "instance": name,
                "output": opamp_node(name, "OUT", pins, nodes),
                "vcc": opamp_node(name, "VCC", pins, nodes),
                "vee": opamp_node(name, "VEE", pins, nodes),
            }
        )

    def add_gain_stage(source: str, gain: float) -> None:
        if math.isclose(gain, 1.0, rel_tol=0.01):
            add_opamp(source, "out", "out")
        elif gain > 1.0:
            inv = "gain_inv"
            lines.extend(
                (
                    f"R_GAIN_FB out {inv} {candidate.gain_feedback:.12g}",
                    f"R_GAIN_G {inv} {reference} 10k",
                )
            )
            add_opamp(source, inv, "out")
        else:
            lines.extend(
                (
                    f"R_ATT_TOP {source} out {candidate.gain_feedback:.12g}",
                    f"R_ATT_BOTTOM out {reference} 10k",
                )
            )

    if spec["filter_type"] in {"notch", "bs"}:
        lines.extend(
            (
                f"R_T1 in nt_rmid {r:.12g}",
                f"R_T2 nt_rmid raw {r:.12g}",
                f"C_TMID nt_rmid {reference} {c:.12g}",
                f"C_TMID_B nt_rmid {reference} {c:.12g}",
                f"C_T1 in nt_cmid {c:.12g}",
                f"C_T2 nt_cmid raw {c:.12g}",
                f"R_TMID nt_cmid {reference} {r:.12g}",
                f"R_TMID_B nt_cmid {reference} {r:.12g}",
            )
        )
        add_gain_stage("raw", 1.0)
    elif spec["filter_type"] == "bp":
        lines.extend(
            (
                f"C_MFB_IN in bp_in {c:.12g}",
                f"R_MFB_IN bp_in bp_inv {r:.12g}",
                f"R_MFB_FB bp_raw bp_inv {r:.12g}",
                f"C_MFB_FB bp_raw bp_inv {c:.12g}",
                f"R_MFB_BIAS bp_inv {reference} 1meg",
            )
        )
        add_opamp(reference, "bp_inv", "bp_raw")
        add_gain_stage("bp_raw", target_gain / 0.5)
    else:
        sections = 2 if spec["filter_type"] == "lp" else 1
        section_output = "in"
        section_gains: list[float]
        if sections == 2:
            q_values = (0.5411961, 1.306563)
            section_gains = [3.0 - 1.0 / q for q in q_values]
        else:
            section_gains = [1.0]
        stage_gain_product = 1.0
        for stage, stage_gain in enumerate(section_gains, start=1):
            output = f"sk{stage}"
            node1, node2, inv = f"n{stage}a", f"n{stage}b", f"n{stage}inv"
            if spec["filter_type"] == "lp":
                lines.extend(
                    (
                        f"R{stage}1 {section_output} {node1} {r:.12g}",
                        f"R{stage}2 {node1} {node2} {r:.12g}",
                        f"C{stage}1 {node1} {output} {c:.12g}",
                        f"C{stage}2 {node2} {reference} {c:.12g}",
                    )
                )
            else:
                lines.extend(
                    (
                        f"C{stage}1 {section_output} {node1} {c:.12g}",
                        f"C{stage}2 {node1} {node2} {c:.12g}",
                        f"R{stage}1 {node1} {output} {r:.12g}",
                        f"R{stage}2 {node2} {reference} {r:.12g}",
                    )
                )
            if math.isclose(stage_gain, 1.0, abs_tol=0.01):
                lines.append(f"R{stage}FB {output} {inv} 1k")
                lines.append(f"R{stage}G {inv} {reference} 100meg")
            else:
                rg = 10_000.0
                rf = nearest_e12(max(1.0, (stage_gain - 1.0) * rg))
                lines.extend(
                    (
                        f"R{stage}FB {output} {inv} {rf:.12g}",
                        f"R{stage}G {inv} {reference} {rg:.12g}",
                    )
                )
            add_opamp(node2, inv, output)
            section_output = output
            stage_gain_product *= stage_gain
        add_gain_stage(section_output, target_gain / stage_gain_product)

    lines.append(f"R_LOAD out 0 {float(spec['load_ohms']):.12g}")
    return "\n".join(lines), connections


def wrapped_difference(actual: float, target: float) -> float:
    return (actual - target + 180.0) % 360.0 - 180.0


def interpolate(points: list[tuple[float, float]], frequency: float, phase: bool = False) -> float:
    frequencies = [point[0] for point in points]
    index = bisect.bisect_left(frequencies, frequency)
    if index < len(points) and math.isclose(
        points[index][0], frequency, rel_tol=1e-12
    ):
        return points[index][1]
    if index == 0 or index == len(points):
        raise SimulationError(f"Frequency {frequency:g} Hz is outside AC data.")
    f0, y0 = points[index - 1]
    f1, y1 = points[index]
    ratio = (math.log(frequency) - math.log(f0)) / (math.log(f1) - math.log(f0))
    delta = wrapped_difference(y1, y0) if phase else y1 - y0
    return y0 + ratio * delta


def region_points(
    points: list[tuple[float, float]], start: float, stop: float, phase: bool = False
) -> list[tuple[float, float]]:
    return [
        (start, interpolate(points, start, phase)),
        *(point for point in points if start < point[0] < stop),
        (stop, interpolate(points, stop, phase)),
    ]


def parse_table(path: Path) -> list[tuple[float, float]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if len(fields) >= 2:
            try:
                rows.append((float(fields[0]), float(fields[1])))
            except ValueError:
                continue
    if not rows:
        raise SimulationError(f"No AC data was written to {path}.")
    return rows


def simulate(
    spec: dict[str, Any],
    model: str,
    pins: list[str],
    candidate: Candidate,
    candidate_index: int,
) -> Result:
    circuit, connections = netlist(spec, model, pins, candidate, candidate_index)
    frequencies = [
        float(value)
        for band in spec["bands"]
        for value in (band["f_start"], band["f_stop"])
    ]
    frequencies.extend(float(item["freq"]) for item in spec.get("phase_constraints", []))
    minimum, maximum = min(frequencies), max(frequencies)
    gain_file = TEMP_NETLIST.with_suffix(".gain.dat")
    phase_file = TEMP_NETLIST.with_suffix(".phase.dat")
    print_nodes = sorted(
        {
            node
            for connection in connections
            for node in (connection["output"], connection["vcc"], connection["vee"])
        }
    )
    deck = [
        circuit,
        ".control",
        "set noaskquit",
        "op",
        *(f"print v({node})" for node in print_nodes),
        f"ac dec 400 {minimum:.12g} {maximum:.12g}",
        f"wrdata {gain_file.relative_to(ROOT)} vdb(out)",
        f"wrdata {phase_file.relative_to(ROOT)} vp(out)",
        "quit",
        ".endc",
        ".end",
        "",
    ]
    TEMP_NETLIST.write_text("\n".join(deck), encoding="utf-8")
    try:
        process = subprocess.run(
            ["ngspice", "-b", str(TEMP_NETLIST)],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise SimulationError(f"ngspice execution failed: {error}") from error
    output = process.stdout + "\n" + process.stderr
    if process.returncode != 0 or re.search(r"(?im)^\s*error\b", output):
        detail = output.strip().splitlines()
        raise SimulationError(
            "ngspice reported an error: " + (detail[-1] if detail else "no output")
        )

    voltages = {
        name.casefold(): float(value)
        for name, value in re.findall(
            r"(?im)^\s*v\(([^)]+)\)\s*=\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)",
            output,
        )
    }
    if not voltages:
        raise SimulationError("ngspice did not report operating-point voltages.")
    headrooms = []
    failure = ""
    for connection in connections:
        try:
            output_v = voltages[connection["output"].casefold()]
            high = voltages[connection["vcc"].casefold()] - output_v
            low = output_v - voltages[connection["vee"].casefold()]
        except KeyError as error:
            raise SimulationError(f"Missing operating-point voltage {error}.") from error
        headrooms.extend((high, low))
        if high < HEADROOM_MIN_V:
            failure = f"{connection['instance']} upper headroom {high:.3f} V < 1.5 V"
        if low < HEADROOM_MIN_V:
            failure = f"{connection['instance']} lower headroom {low:.3f} V < 1.5 V"
    min_headroom = min(headrooms)

    gain_points = parse_table(gain_file)
    phase_points = [(f, math.degrees(p)) for f, p in parse_table(phase_file)]
    if len(gain_points) != len(phase_points) or any(
        not math.isclose(g[0], p[0], rel_tol=1e-9)
        for g, p in zip(gain_points, phase_points)
    ):
        raise SimulationError("Gain and phase data use different frequency grids.")

    terms = []
    for band in spec["bands"]:
        start, stop = float(band["f_start"]), float(band["f_stop"])
        samples = region_points(gain_points, start, stop)
        gains = [value for _, value in samples]
        if band["type"] == "passband":
            target, tolerance = (
                float(band["target_gain_db"]),
                float(band["tolerance_db"]),
            )
            terms.append(max(abs(value - target) / tolerance for value in gains))
        else:
            excess = max(0.0, max(gains) - float(band["max_gain_db"]))
            terms.append(0.0 if excess == 0.0 else 1.0 + excess)
    for constraint in spec.get("phase_constraints", []):
        phase = interpolate(
            phase_points, float(constraint["freq"]), phase=True
        )
        deviation = abs(
            wrapped_difference(phase, float(constraint["target_deg"]))
        )
        terms.append(deviation / float(constraint["tolerance_deg"]))
    score = max(terms, default=0.0)
    passed = score <= 1.0 and min_headroom >= HEADROOM_MIN_V
    if not failure and score > 1.0:
        failure = f"frequency-mask error_score {score:.3f} > 1.0"
    return Result(model, score, min_headroom, passed, failure)


def run_spec(spec_path: Path, models: list[tuple[str, list[str]]]) -> tuple[str, Result, int]:
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    validate_spec(spec)
    grid = candidates(spec)
    results: list[Result] = []
    attempted = 0
    for model, pins in models:
        for index, candidate in enumerate(grid, start=1):
            attempted += 1
            try:
                result = simulate(spec, model, pins, candidate, index)
            except SimulationError as error:
                result = Result(model, None, None, False, str(error))
            results.append(result)
    def rank(result: Result) -> tuple[float, float]:
        score = result.score if result.score is not None else math.inf
        headroom = result.min_headroom if result.min_headroom is not None else -math.inf
        return score, -headroom
    best = min(results, key=rank)
    return spec_path.name, best, attempted


def main() -> int:
    args = parse_args()
    if shutil.which("ngspice") is None:
        print("error: ngspice was not found on PATH", file=sys.stderr)
        return 2
    models = load_models()
    if args.all:
        paths = sorted(BENCHMARKS.glob("*.json"))
    else:
        path = args.spec if args.spec.is_absolute() else ROOT / args.spec
        paths = [path]
    if not paths:
        print("error: no benchmark specifications found", file=sys.stderr)
        return 2

    rows = []
    for path in paths:
        try:
            rows.append(run_spec(path, models))
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
            print(f"error: {path}: {error}", file=sys.stderr)
            return 2

    for temporary_path in (
        TEMP_NETLIST,
        TEMP_NETLIST.with_suffix(".gain.dat"),
        TEMP_NETLIST.with_suffix(".phase.dat"),
    ):
        temporary_path.unlink(missing_ok=True)

    headers = (
        "benchmark",
        "passed",
        "best_opamp",
        "simulations_run",
        "min_headroom_v",
        "error_score",
        "failure_reason",
    )
    rendered = []
    for name, result, count in rows:
        reason = result.failure_reason or "-"
        rendered.append(
            (
                name,
                str(result.passed).lower(),
                result.opamp,
                str(count),
                f"{result.min_headroom:.3f}" if result.min_headroom is not None else "n/a",
                f"{result.score:.3f}" if result.score is not None else "n/a",
                reason[:64] + ("..." if len(reason) > 64 else ""),
            )
        )
    widths = [
        max(len(headers[index]), *(len(row[index]) for row in rendered))
        for index in range(len(headers))
    ]
    print(" | ".join(value.ljust(widths[index]) for index, value in enumerate(headers)))
    print("-+-".join("-" * width for width in widths))
    for row in rendered:
        print(" | ".join(value.ljust(widths[index]) for index, value in enumerate(row)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
