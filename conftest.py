import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent
RUN_LOG = ROOT / "runs/log.jsonl"
TRACES_DIR = ROOT / "reports/traces"
DEFAULT_MAX_RUNS = 12
FILTER_TEST = "test_universal_frequency_mask_contract"


def _run_budget() -> int:
    raw_budget = os.environ.get("RUN_BUDGET", str(DEFAULT_MAX_RUNS))
    try:
        budget = int(raw_budget)
    except ValueError as error:
        raise pytest.UsageError("RUN_BUDGET must be a positive integer.") from error
    if budget <= 0:
        raise pytest.UsageError("RUN_BUDGET must be a positive integer.")
    return budget


def _logged_run_count() -> int:
    if not RUN_LOG.exists():
        return 0
    with RUN_LOG.open(encoding="utf-8") as log_file:
        return sum(1 for line in log_file if line.strip())


def _next_trace_number() -> int:
    existing = [
        int(path.stem.split("_")[1])
        for path in TRACES_DIR.glob("iter_*.json")
        if path.stem.split("_")[-1].isdigit()
    ]
    return max(existing, default=0) + 1


def pytest_runtest_setup(item: pytest.Item) -> None:
    if item.name != FILTER_TEST:
        return
    budget = _run_budget()
    count = _logged_run_count()
    if count >= budget:
        pytest.fail(
            f"Run budget exhausted: {count}/{budget} verification runs are logged. "
            "Increase RUN_BUDGET to authorize more runs.",
            pytrace=False,
        )
    item._filter_trace_path = TRACES_DIR / f"iter_{_next_trace_number()}.json"


def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    if (
        item.name != FILTER_TEST
        or call.when != "call"
        or not hasattr(item, "_filter_trace_path")
    ):
        return
    trace_path = item._filter_trace_path
    if not trace_path.is_file():
        return

    trace = json.loads(trace_path.read_text(encoding="utf-8"))
    spec = json.loads((ROOT / "spec.json").read_text(encoding="utf-8"))
    circuit = (ROOT / "circuits/filter.cir").read_bytes()
    headrooms = [
        min(float(instance["upper_headroom"]), float(instance["lower_headroom"]))
        for name, instance in trace["operating_point"].items()
        if isinstance(instance, dict) and "upper_headroom" in instance
    ]
    passbands = [band for band in trace["bands"] if band["type"] == "passband"]
    stopbands = [band for band in trace["bands"] if band["type"] == "stopband"]
    passband_min_db = (
        min(float(band["measured_min_db"]) for band in passbands)
        if passbands
        else None
    )
    stopband_attenuation_db = (
        passband_min_db - max(float(band["measured_max_db"]) for band in stopbands)
        if passband_min_db is not None and stopbands
        else None
    )

    entry = {
        "run_id": str(uuid.uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "filter_type": spec["filter_type"],
        "opamp_model": spec["opamp_model"]["name"],
        "passed": bool(trace["passed"] and call.excinfo is None),
        "min_headroom_v": min(headrooms) if headrooms else None,
        "error_score": trace["error_score"],
        "circuit_sha256": hashlib.sha256(circuit).hexdigest(),
        "band_metrics": trace["bands"],
        "passband_gain_min_db": passband_min_db,
        "stopband_attenuation_db": stopband_attenuation_db,
    }
    RUN_LOG.parent.mkdir(parents=True, exist_ok=True)
    with RUN_LOG.open("a", encoding="utf-8") as log_file:
        log_file.write(json.dumps(entry, sort_keys=True) + "\n")
