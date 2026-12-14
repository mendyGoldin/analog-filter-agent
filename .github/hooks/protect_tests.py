import json
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
payload = json.load(sys.stdin)
tool = payload.get("toolName", "")
args = payload.get("toolArgs", {})

if isinstance(args, str):
    try:
        args = json.loads(args)
    except ValueError:
        pass


def _normalize(value) -> str:
    text = value if isinstance(value, str) else json.dumps(value)
    return text.replace("\\\\", "/").replace("\\", "/")


def _extract_test_paths(text: str) -> list[str]:
    matches = re.findall(r"(?:^|[\s\"'=:./])(tests/[A-Za-z0-9_./-]+)", text)
    if "test_filter_spec.py" in text and "tests/test_filter_spec.py" not in matches:
        matches.append("tests/test_filter_spec.py")
    return list(dict.fromkeys(matches))


def _is_tracked(rel_path: str) -> bool:
    proc = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-files", "--error-unmatch", "--", rel_path],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode == 0


def changes_spec(tool_name: str, tool_args) -> bool:
    raw_norm = _normalize(tool_args)
    if isinstance(tool_args, dict):
        path_val = _normalize(str(tool_args.get("path", "")))
        cmd_val = _normalize(str(tool_args.get("command", "")))
    else:
        path_val = raw_norm
        cmd_val = raw_norm

    target_text = path_val if tool_name != "apply_patch" else raw_norm
    if tool_name in ("edit", "create", "apply_patch", "str_replace_editor", "write"):
        return any(_is_tracked(rel) for rel in _extract_test_paths(target_text))

    if tool_name in ("bash", "write_bash", "powershell", "write_powershell"):
        candidates = _extract_test_paths(cmd_val)
        if not candidates and "tests" not in cmd_val:
            return False
        write_ops = re.search(
            r"(>|>>|\btee\b|\bsed\b|\bawk\b|\brm\b|\bmv\b|\bcp\b|\bchmod\b|"
            r"\btruncate\b|\bunlink\b|open\s*\(|write_(text|bytes)\s*\(|"
            r"\bgit\s+(checkout|restore|rm|reset)\b)",
            cmd_val,
        )
        if not write_ops:
            return False
        return any(_is_tracked(rel) for rel in candidates) or bool(
            re.search(r"\bgit\s+(checkout|restore|rm|reset)\b.*\btests\b", cmd_val)
        )

    return False


if changes_spec(tool, args):
    print(json.dumps({
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            "Denied by preToolUse hook: committed tests under tests/ are read-only "
            "for the agent. Fix implementation files instead."
        ),
    }))
