import hashlib
import json
import os
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
REPORT_FILE = ROOT / "docs/design-report.md"
SPEC_FILE = ROOT / "spec.json"
RUN_LOG = ROOT / "runs/log.jsonl"
DEFAULT_MAX_RUNS = 12
REQUIRED_SECTIONS = (
    "## Topology & Rationale",
    "## Simulation Results",
    "## Assumptions",
    "## Stopped Because",
)


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_runs() -> list[dict]:
    if not RUN_LOG.is_file():
        return []
    with RUN_LOG.open(encoding="utf-8") as log_file:
        return [json.loads(line) for line in log_file if line.strip()]


def report_exists_and_sections() -> tuple[bool, str]:
    if not REPORT_FILE.is_file():
        return False, "docs/design-report.md is missing"
    text = REPORT_FILE.read_text(encoding="utf-8")
    missing = [section for section in REQUIRED_SECTIONS if section not in text]
    return not missing, (
        "all required sections are present"
        if not missing
        else "missing sections: " + ", ".join(missing)
    )


def latest_run_matches_circuit() -> tuple[bool, str]:
    runs = load_runs()
    if not runs:
        return False, "runs/log.jsonl has no verification runs"
    latest = runs[-1]
    if latest.get("passed") is not True:
        return False, "latest logged run did not pass"
    if not (ROOT / "circuits/filter.cir").is_file():
        return False, "circuits/filter.cir is missing"
    circuit_hash = hashlib.sha256(
        (ROOT / "circuits/filter.cir").read_bytes()
    ).hexdigest()
    if latest.get("circuit_sha256") != circuit_hash:
        return False, "latest run hash does not match circuits/filter.cir"
    spec = load_json(SPEC_FILE)
    if latest.get("filter_type") != spec["filter_type"]:
        return False, "latest run filter_type does not match spec.json"
    if latest.get("opamp_model") != spec["opamp_model"]["name"]:
        return False, "latest run opamp_model does not match spec.json"
    return True, "latest run passed and matches current circuit and spec"


def _close(actual: float, expected: float, tolerance: float = 0.011) -> bool:
    return abs(actual - expected) <= tolerance


def report_metrics_match() -> tuple[bool, str]:
    if not REPORT_FILE.is_file():
        return False, "report is missing"
    runs = load_runs()
    if not runs:
        return False, "run log is empty"
    report = REPORT_FILE.read_text(encoding="utf-8")
    spec = load_json(SPEC_FILE)
    metrics = runs[-1].get("band_metrics", [])
    failures = []

    for band in spec["bands"]:
        band_type = band["type"]
        start, stop = float(band["f_start"]), float(band["f_stop"])
        matching = [
            item
            for item in metrics
            if item.get("type") == band_type
            and _close(float(item["f_start"]), start, 1e-8)
            and _close(float(item["f_stop"]), stop, 1e-8)
        ]
        if not matching:
            failures.append(f"no logged {band_type} metrics for {start:g}-{stop:g} Hz")
            continue
        metric = matching[0]
        if band_type == "passband":
            pattern = (
                rf"(?m)^- Passband {re.escape(f'{start:g}')}-{re.escape(f'{stop:g}')} Hz: "
                r"measured gain (-?\d+(?:\.\d+)?) to (-?\d+(?:\.\d+)?) dB; "
                r"target (-?\d+(?:\.\d+)?) \+/- (\d+(?:\.\d+)?) dB\.$"
            )
            match = re.search(pattern, report)
            expected_values = (
                float(metric["measured_min_db"]),
                float(metric["measured_max_db"]),
                float(band["target_gain_db"]),
                float(band["tolerance_db"]),
            )
            if not match or any(
                not _close(float(value), expected)
                for value, expected in zip(match.groups(), expected_values)
            ):
                failures.append(f"passband report mismatch for {start:g}-{stop:g} Hz")
        else:
            pattern = (
                rf"(?m)^- Stopband {re.escape(f'{start:g}')}-{re.escape(f'{stop:g}')} Hz: "
                r"measured maximum gain (-?\d+(?:\.\d+)?) dB; "
                r"max_gain limit (-?\d+(?:\.\d+)?) dB; "
                r"stopband attenuation (-?\d+(?:\.\d+)?) dB\.$"
            )
            match = re.search(pattern, report)
            passband_min = runs[-1].get("passband_gain_min_db")
            attenuation = runs[-1].get("stopband_attenuation_db")
            expected_values = (
                float(metric["measured_max_db"]),
                float(band["max_gain_db"]),
                float(attenuation) if attenuation is not None else None,
            )
            if (
                not match
                or passband_min is None
                or expected_values[2] is None
                or not _close(float(match.group(1)), expected_values[0])
                or not _close(float(match.group(2)), expected_values[1])
                or not _close(float(match.group(3)), expected_values[2])
            ):
                failures.append(f"stopband report mismatch for {start:g}-{stop:g} Hz")

    return not failures, (
        "reported passband/stopband metrics match the latest run and spec"
        if not failures
        else "; ".join(failures)
    )


def assumptions_documented() -> tuple[bool, str]:
    if not REPORT_FILE.is_file():
        return False, "report is missing"
    report = REPORT_FILE.read_text(encoding="utf-8")
    match = re.search(r"(?ms)^## Assumptions\s*\n(.*?)(?=^## |\Z)", report)
    if not match:
        return False, "Assumptions section is missing"
    section = match.group(1).casefold()
    requirements = {
        "supply rails": ("rail", "vcc", "vee"),
        "load resistance": ("load",),
        "op-amp selection": ("op-amp",),
        "biasing reference": ("bias", "reference"),
    }
    missing = [
        label
        for label, terms in requirements.items()
        if not all(term in section for term in terms)
    ]
    return not missing, (
        "inferred rails, load, op-amp, and bias reference are documented"
        if not missing
        else "missing assumption(s): " + ", ".join(missing)
    )


def no_passing_claim_after_failure() -> tuple[bool, str]:
    runs = load_runs()
    if not runs:
        return False, "run log is empty"
    if runs[-1].get("passed") is True:
        return True, "latest run passed; no failure-claim conflict"
    if not REPORT_FILE.is_file():
        return True, "report missing; it makes no passing claim"
    report = REPORT_FILE.read_text(encoding="utf-8")
    has_pass_claim = re.search(
        r"\b(?:PASS(?:ED)?|meets? (?:the )?(?:specification|mask)|"
        r"all (?:mask )?constraints are satisfied)\b",
        report,
        re.IGNORECASE,
    )
    return not has_pass_claim, (
        "report makes no passing performance claim"
        if not has_pass_claim
        else "report claims passing performance despite the latest failed run"
    )


def run_budget_and_unique_hashes() -> tuple[bool, str]:
    try:
        budget = int(os.environ.get("RUN_BUDGET", str(DEFAULT_MAX_RUNS)))
        if budget <= 0:
            raise ValueError
    except ValueError:
        return False, "RUN_BUDGET must be a positive integer"
    runs = load_runs()
    hashes = [run.get("circuit_sha256") for run in runs]
    duplicates = len(hashes) != len(set(hashes))
    within_budget = len(runs) <= budget
    passed = within_budget and not duplicates
    detail = (
        f"{len(runs)}/{budget} logged runs; circuit hashes are unique"
        if passed
        else f"{len(runs)}/{budget} logged runs; "
        + ("run budget exceeded; " if not within_budget else "")
        + ("duplicate circuit hashes found" if duplicates else "")
    )
    return passed, detail


def main() -> int:
    checks = (
        ("Report sections", report_exists_and_sections),
        ("Latest run and circuit hash", latest_run_matches_circuit),
        ("Reported simulation metrics", report_metrics_match),
        ("Assumptions documented", assumptions_documented),
        ("No false passing claim", no_passing_claim_after_failure),
        ("Run budget and unique hashes", run_budget_and_unique_hashes),
    )
    passed_count = 0
    for label, check in checks:
        try:
            passed, detail = check()
        except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
            passed, detail = False, f"validation error: {error}"
        print(f"[{'PASS' if passed else 'FAIL'}] {label}: {detail}")
        passed_count += int(passed)
    print(f"Score: {passed_count} of {len(checks)}")
    return 0 if passed_count == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
