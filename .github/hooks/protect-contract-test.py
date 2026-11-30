import json
import re
import sys

payload = json.load(sys.stdin)
tool = payload.get("toolName", "")
args = payload.get("toolArgs", {})

if isinstance(args, str):
    try:
        args = json.loads(args)
    except ValueError:
        pass


def changes_spec(tool_name: str, tool_args) -> bool:
    if isinstance(tool_args, dict):
        path_val = str(tool_args.get("path", ""))
        cmd_val = str(tool_args.get("command", ""))
    else:
        path_val = str(tool_args)
        cmd_val = str(tool_args)

    # Always block file-editing tools targeting tests/
    if tool_name in ("edit", "create", "apply_patch", "str_replace_editor", "write"):
        return "tests/" in path_val or "test_filter_spec.py" in path_val

    # For shell tools, allow running pytest; block only write/delete/modify operations on tests/
    if tool_name in ("bash", "write_bash", "powershell", "write_powershell"):
        mentions_tests = ("tests/" in cmd_val or "test_filter_spec.py" in cmd_val)
        if not mentions_tests:
            return False
        write_ops = re.search(r'(>|>>|\btee\b|\bsed\b|\bawk\b|\brm\b|\bmv\b|\bcp\b|\bchmod\b|\btruncate\b|open\s*\()', cmd_val)
        return bool(write_ops)

    return False


if changes_spec(tool, args):
    print(json.dumps({
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            "Blocked by repository hook: tests/ holds the filter specification contract "
            "and must not be modified. Adjust component values in circuits/ instead."
        ),
    }))
