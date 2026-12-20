#!/usr/bin/env bash
# Initialize the shared `~/.cam/` Common Agents Memory vault (or custom `--vault`).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

if command -v python3 >/dev/null 2>&1; then
  exec python3 "${SCRIPT_DIR}/init_cam.py" "$@"
elif command -v python >/dev/null 2>&1; then
  exec python "${SCRIPT_DIR}/init_cam.py" "$@"
fi

# Pure bash fallback
VAULT="${CAM_VAULT:-${HOME}/.cam}"
FORCE=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --vault) VAULT="$2"; shift 2 ;;
    --force) FORCE=1; shift ;;
    -h|--help)
      echo "Usage: $0 [--vault DIR] [--force]"
      exit 0
      ;;
    *) VAULT="$1"; shift ;;
  esac
done

mkdir -p "${VAULT}"
for name in INDEX.md handoff-current.md; do
  dst="${VAULT}/${name}"
  if [[ -f "${dst}" && "${FORCE}" -eq 0 ]]; then
    echo "[cam:init] kept existing ${dst}"
  else
    cp "${REPO_ROOT}/templates/cam/${name}" "${dst}"
    echo "[cam:init] wrote ${dst}"
  fi
done
echo "[cam:init] vault ready at ${VAULT}"
