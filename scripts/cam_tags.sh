#!/usr/bin/env bash
# Audit, plan, apply, suggest, and find gaps for CAM vault tags (`~/.cam/`).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

for py in python3 python; do
  if command -v "$py" >/dev/null 2>&1 \
    && "$py" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
    exec "$py" "${SCRIPT_DIR}/cam_tags.py" "$@"
  fi
done

echo "[cam:tags] error: Python 3.10+ is required to run cam_tags.py." >&2
exit 1
