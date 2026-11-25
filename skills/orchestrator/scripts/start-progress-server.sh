#!/usr/bin/env bash
set -euo pipefail

# Launch the Progress Update Server in a dedicated Rex pane whenever Rex Server
# is reachable (not only when REX_SESSION is set), or fall back to background
# if Rex is unavailable or --no-rex is passed.
#
# Usage:
#   bash scripts/start-progress-server.sh --run-dir .opencode-orch/<run-id> [--port 8765] [--rex|--no-rex] [--no-tailscale] [--no-rex-forward]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN_DIR=""
PORT="8765"
USE_REX="auto"
TAILSCALE_MODE="auto"
REX_FORWARD_MODE="auto"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --run-dir)         RUN_DIR="$2"; shift 2 ;;
    --port)            PORT="$2"; shift 2 ;;
    --rex)             USE_REX="true"; shift ;;
    --no-rex)          USE_REX="false"; shift ;;
    --tailscale)       TAILSCALE_MODE="on"; shift ;;
    --no-tailscale)    TAILSCALE_MODE="off"; shift ;;
    --rex-forward)     REX_FORWARD_MODE="on"; shift ;;
    --no-rex-forward)  REX_FORWARD_MODE="off"; shift ;;
    *)                 echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$RUN_DIR" ]]; then
  echo "Error: --run-dir is required." >&2
  exit 2
fi

mkdir -p "$RUN_DIR"
RUN_DIR_ABS="$(cd "$RUN_DIR" && pwd)"
RUN_ID="$(basename "$RUN_DIR_ABS")"
SERVER_PY="${SCRIPT_DIR}/progress-server.py"

find_rex() {
  if command -v rex >/dev/null 2>&1; then
    command -v rex
    return 0
  fi
  local candidates=(
    "$HOME/Library/Application Support/com.superlogical.rex/RexServer/Versions/Current/Rex Server.app/Contents/MacOS/rex"
    "/Applications/Rex.app/Contents/Helpers/Rex Server.rex/Contents/MacOS/rex"
    "/Applications/Rex Beta.app/Contents/Helpers/Rex Server.rex/Contents/MacOS/rex"
  )
  local c
  for c in "${candidates[@]}"; do
    if [[ -x "$c" ]]; then
      printf '%s\n' "$c"
      return 0
    fi
  done
  return 1
}

rex_server_reachable() {
  local bin="$1"
  [[ -n "${REX_SESSION:-}" ]] && return 0
  "$bin" list >/dev/null 2>&1 || "$bin" session list >/dev/null 2>&1
}

REX_BIN=""
if [[ "$USE_REX" != "false" ]]; then
  REX_BIN="$(find_rex || true)"
fi

SHOULD_USE_REX=false
if [[ "$USE_REX" == "true" && -n "$REX_BIN" ]]; then
  SHOULD_USE_REX=true
elif [[ "$USE_REX" == "auto" && -n "$REX_BIN" ]] && rex_server_reachable "$REX_BIN"; then
  SHOULD_USE_REX=true
fi

if [[ "$SHOULD_USE_REX" == "true" ]]; then
  REX_ARGS=(run)
  if [[ -n "${REX_SESSION:-}" ]]; then
    REX_ARGS+=(-s "$REX_SESSION")
  fi
  REX_ARGS+=(--label "Progress Server: ${RUN_ID}" --focus=false -c "$RUN_DIR_ABS" --keep-open --)
  if ! "$REX_BIN" "${REX_ARGS[@]}" python3 "$SERVER_PY" --run-dir "$RUN_DIR_ABS" --port "$PORT" --tailscale "$TAILSCALE_MODE" --rex-forward "$REX_FORWARD_MODE"; then
    echo "Warning: Rex pane launch failed; falling back to background progress server." >&2
    nohup python3 "$SERVER_PY" --run-dir "$RUN_DIR_ABS" --port "$PORT" --tailscale "$TAILSCALE_MODE" --rex-forward "$REX_FORWARD_MODE" > "${RUN_DIR_ABS}/progress-server.log" 2>&1 &
  fi
else
  nohup python3 "$SERVER_PY" --run-dir "$RUN_DIR_ABS" --port "$PORT" --tailscale "$TAILSCALE_MODE" --rex-forward "$REX_FORWARD_MODE" > "${RUN_DIR_ABS}/progress-server.log" 2>&1 &
fi

# Wait up to 5s for progress-url.txt (allows Tailscale Serve handshake to finish)
for _ in $(seq 1 25); do
  if [[ -f "${RUN_DIR_ABS}/progress-url.txt" ]]; then
    cat "${RUN_DIR_ABS}/progress-url.txt"
    exit 0
  fi
  sleep 0.2
done

echo "Progress server starting (check ${RUN_DIR_ABS}/progress-url.txt)"
