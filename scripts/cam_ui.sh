#!/usr/bin/env bash
# Launch or inspect the local CAM Memory Navigator (Tree + Disjoint Force Graph).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if command -v python3 >/dev/null 2>&1; then
  exec python3 "${SCRIPT_DIR}/cam_ui.py" "$@"
elif command -v python >/dev/null 2>&1; then
  exec python "${SCRIPT_DIR}/cam_ui.py" "$@"
else
  echo "[cam:ui] error: Python 3 is required to run cam_ui.py." >&2
  exit 1
fi
