#!/bin/bash
# Runs the server's AST lint rules (the same ones CI runs) on a Python file
# right after it is edited, so the agent sees a violation immediately.
FILE_PATH=$(jq -r '.tool_input.file_path // .tool_input.path // ""')
[[ "$FILE_PATH" =~ /server/(polar|scripts|tests)/.*\.py$ ]] || exit 0
SERVER_DIR="${FILE_PATH%%/server/*}/server"
if ! OUTPUT=$(cd "$SERVER_DIR" && uv run --quiet python -m scripts.linters "$FILE_PATH" 2>&1); then
  echo "$OUTPUT" | grep -v '^warning:' >&2
  exit 2
fi
