#!/usr/bin/env bash
# Audit, plan, apply, suggest, and find gaps for CAM vault tags (`~/.cam/`).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if command -v python3 >/dev/null 2>&1; then
  exec python3 "${SCRIPT_DIR}/cam_tags.py" "$@"
elif command -v python >/dev/null 2>&1; then
  exec python "${SCRIPT_DIR}/cam_tags.py" "$@"
else
  echo "[cam:tags] error: Python 3 is required to run cam_tags.py." >&2
  exit 1
fi
