import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_sc5_scorecard_cli_passes_six_of_six():
    result = subprocess.run(
        [sys.executable, "score.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "Score: 6 of 6" in result.stdout


def test_sc5_scorecard_cli_fails_on_invalid_budget():
    env = os.environ.copy()
    env["RUN_BUDGET"] = "0"
    result = subprocess.run(
        [sys.executable, "score.py"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "[FAIL] Run budget and unique hashes:" in result.stdout
    assert "Score: 5 of 6" in result.stdout
