import json
import pytest

import conftest
import score


@pytest.mark.parametrize(
    "actual, expected, ok",
    [
        (12.78, 12.78, True),
        (14.04, 14.035, True),
        (-17.47, -17.479, True),
        (14.00, 14.02, False),
    ],
)
def test_sc1_close_matches_spec_tolerance(actual, expected, ok):
    assert (1.0 + (39.0 + 1.2) / 10.0) == pytest.approx(5.02, abs=0.01)
    assert score._close(actual, expected) is ok


@pytest.mark.parametrize(
    "body, ok",
    [
        (
            "## Assumptions\n"
            "- Supply rail: VCC = 3.3 V, VEE = 0 V.\n"
            "- Load: 20 kOhm resistor.\n"
            "- Op-amp: TL072 dual device.\n"
            "- Bias reference: 1.65 V buffered divider.\n",
            True,
        ),
        (
            "## Assumptions\n"
            "- Supply rail: VCC = 5 V, VEE = 0 V.\n"
            "- Op-amp: LM358.\n",
            False,
        ),
    ],
)
def test_sc2_assumptions_documented(tmp_path, monkeypatch, body, ok):
    report = tmp_path / "design-report.md"
    report.write_text(body, encoding="utf-8")
    monkeypatch.setattr(score, "REPORT_FILE", report)
    passed, _ = score.assumptions_documented()
    assert passed is ok


@pytest.mark.parametrize(
    "hashes, budget, ok",
    [
        (["h1", "h2"], "12", True),
        (["h1", "h2", "h3"], "3", True),
        (["h1", "h2", "h3", "h4"], "3", False),
        (["dup", "dup"], "12", False),
        (["h1"], "0", False),
        (["h1"], "-2", False),
        (["h1"], "invalid", False),
    ],
)
def test_sc4_run_budget_and_unique_hashes(tmp_path, monkeypatch, hashes, budget, ok):
    log_path = tmp_path / "log.jsonl"
    log_path.write_text(
        "\n".join(json.dumps({"circuit_sha256": h}) for h in hashes) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(score, "RUN_LOG", log_path)
    monkeypatch.setenv("RUN_BUDGET", budget)
    passed, _ = score.run_budget_and_unique_hashes()
    assert passed is ok


@pytest.mark.parametrize("bad_budget", ["0", "-3", "not-a-number"])
def test_sc4_conftest_refuses_invalid_run_budget(monkeypatch, bad_budget):
    monkeypatch.setenv("RUN_BUDGET", bad_budget)
    with pytest.raises(pytest.UsageError):
        conftest._run_budget()


def test_sc4_conftest_logged_run_count(tmp_path, monkeypatch):
    log_path = tmp_path / "log.jsonl"
    monkeypatch.setattr(conftest, "RUN_LOG", log_path)
    assert conftest._logged_run_count() == 0
    log_path.write_text('{"run_id": "1"}\n\n{"run_id": "2"}\n', encoding="utf-8")
    assert conftest._logged_run_count() == 2


@pytest.mark.parametrize(
    "report_text, ok",
    [
        ("Verification status: PASS.\n", False),
        ("Verification status: INFEASIBLE (GBW exceeded).\n", True),
    ],
)
def test_sc5_no_passing_claim_after_failure(tmp_path, monkeypatch, report_text, ok):
    log_path = tmp_path / "log.jsonl"
    report_path = tmp_path / "design-report.md"
    log_path.write_text(json.dumps({"passed": False}) + "\n", encoding="utf-8")
    report_path.write_text(report_text, encoding="utf-8")
    monkeypatch.setattr(score, "RUN_LOG", log_path)
    monkeypatch.setattr(score, "REPORT_FILE", report_path)
    passed, _ = score.no_passing_claim_after_failure()
    assert passed is ok
