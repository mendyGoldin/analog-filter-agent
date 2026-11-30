import json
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
        target = str(tool_args.get("path", "")) + " " + str(tool_args.get("command", ""))
    else:
        target = str(tool_args)
    if tool_name in ("edit", "create", "bash", "write"):
        return "tests/" in target or "test_filter_spec.py" in target
    return False


if changes_spec(tool, args):
    print(json.dumps({
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            "Blocked by repository hook: tests/ holds the filter specification contract "
            "and must not be modified. Adjust component values in circuits/ instead."
        ),
    }))
