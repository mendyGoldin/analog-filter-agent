#!/usr/bin/env bash
# Start filter-designer inside the wall.
cd "$(dirname "$0")" || exit 1
# 1. The glass door: lets Python start, Read-Only. Saved the first time; skipped after that.
door="$HOME/.local/share/uv"
if ! copilot config sandbox.userPolicy.filesystem.readonlyPaths 2>/dev/null | grep -qxF "$door"; then
  copilot config sandbox.userPolicy.filesystem.readonlyPaths "$door" >/dev/null || exit 1
fi
# 2. The wall, and the agent.
exec copilot --agent filter-designer --sandbox "$@"
