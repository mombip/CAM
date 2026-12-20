#!/usr/bin/env bash
# Initialize, refresh, or serve the `@tobilu/qmd` index for the shared `~/.cam/` vault.
set -euo pipefail

COLLECTION="${CAM_QMD_COLLECTION:-cam}"
VAULT="${CAM_VAULT:-${HOME}/.cam}"
PORT=8181
NO_EMBED=0
ACTION="sync"

while [[ $# -gt 0 ]]; do
  case "$1" in
    sync|serve|status) ACTION="$1"; shift ;;
    --vault) VAULT="$2"; shift 2 ;;
    --collection) COLLECTION="$2"; shift 2 ;;
    --port) PORT="$2"; shift 2 ;;
    --no-embed) NO_EMBED=1; shift ;;
    -h|--help)
      cat <<'EOF'
Usage: qmd_sync.sh [sync|serve|status] [options]
  sync    Register ~/.cam as a QMD collection, run qmd update, and run qmd embed (default)
  serve   Start the shared local QMD HTTP MCP server on port 8181
  status  Show QMD binary status and collections
Options:
  --vault DIR           CAM vault directory (default: $CAM_VAULT or ~/.cam)
  --collection NAME     QMD collection name (default: cam)
  --port PORT           HTTP MCP port (default: 8181)
  --no-embed            Skip `qmd embed` during sync
EOF
      exit 0
      ;;
    *) echo "[cam:qmd] unknown argument: $1" >&2; exit 2 ;;
  esac
done

if ! command -v qmd >/dev/null 2>&1; then
  echo "[cam:qmd] 'qmd' is not installed. Install with: npm install -g @tobilu/qmd" >&2
  echo "[cam:qmd] CAM's built-in zero-dependency BM25F search works automatically without QMD." >&2
  exit 1
fi

case "${ACTION}" in
  sync)
    if [[ ! -d "${VAULT}" ]]; then
      echo "[cam:qmd] CAM vault not found at ${VAULT}. Run init_cam first." >&2
      exit 1
    fi
    qmd collection add "${VAULT}" --name "${COLLECTION}" || true
    qmd update
    if [[ "${NO_EMBED}" -eq 0 ]]; then
      qmd embed
    fi
    echo "[cam:qmd] sync complete for collection '${COLLECTION}' (${VAULT})."
    ;;
  serve)
    echo "[cam:qmd] starting QMD MCP HTTP server at http://localhost:${PORT}/mcp"
    exec qmd mcp --http --port "${PORT}"
    ;;
  status)
    echo "[cam:qmd] vault: ${VAULT}"
    echo "[cam:qmd] binary: $(command -v qmd)"
    qmd collection list || true
    ;;
esac
