#!/usr/bin/env bash
# Install CAM (Common Agents Memory) into a workspace or global user directory.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if command -v python3 >/dev/null 2>&1; then
  exec python3 "${SCRIPT_DIR}/install_cam.py" "$@"
elif command -v python >/dev/null 2>&1; then
  exec python "${SCRIPT_DIR}/install_cam.py" "$@"
else
  echo "[cam:install] error: Python 3 is required to run install_cam.py." >&2
  exit 1
fi
