#!/usr/bin/env bash
set -euo pipefail

# Run a command inside a visible Rex pane when inside a Rex session (REX_SESSION set),
# or fall back seamlessly to running the command directly.
#
# Usage:
#   bash scripts/run-in-rex.sh --label "OpenCode: orch-sol" [--cwd /path] [--log /path/to/out.log] [--no-rex] -- <cmd...>

LABEL="Orchestrator Agent"
WORK_DIR="$PWD"
LOG_FILE=""
USE_REX="auto"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --label)  LABEL="$2"; shift 2 ;;
    --cwd|-c) WORK_DIR="$2"; shift 2 ;;
    --log)    LOG_FILE="$2"; shift 2 ;;
    --rex)    USE_REX="true"; shift ;;
    --no-rex) USE_REX="false"; shift ;;
    --)       shift; break ;;
    *)        echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ $# -eq 0 ]]; then
  echo "Error: provide a command after '--'." >&2
  exit 2
fi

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
if [[ "$USE_REX" == "true" ]]; then
  if [[ -n "$REX_BIN" ]]; then
    SHOULD_USE_REX=true
  else
    echo "Warning: --rex requested but rex CLI not found; running directly." >&2
  fi
elif [[ "$USE_REX" == "auto" && -n "$REX_BIN" ]] && rex_server_reachable "$REX_BIN"; then
  SHOULD_USE_REX=true
fi

if [[ "$SHOULD_USE_REX" == "true" ]]; then
  REX_ARGS=(run)
  if [[ -n "${REX_SESSION:-}" ]]; then
    REX_ARGS+=(-s "$REX_SESSION")
  fi
  REX_ARGS+=(--label "$LABEL" --focus=false -c "$WORK_DIR" --keep-open --wait --)

  if [[ -n "$LOG_FILE" ]]; then
    mkdir -p "$(dirname "$LOG_FILE")"
    # Run inside bash with pipefail so output streams live in the Rex pane AND is saved to LOG_FILE.
    exec "$REX_BIN" "${REX_ARGS[@]}" bash -lc '
      set -euo pipefail
      log_file="$1"; shift
      printf "=== %s ===\n" "$1"; shift
      "$@" 2>&1 | tee "$log_file"
    ' _ "$LOG_FILE" "$LABEL" "$@"
  else
    exec "$REX_BIN" "${REX_ARGS[@]}" "$@"
  fi
else
  cd "$WORK_DIR"
  if [[ -n "$LOG_FILE" ]]; then
    mkdir -p "$(dirname "$LOG_FILE")"
    "$@" 2>&1 | tee "$LOG_FILE"
  else
    exec "$@"
  fi
fi
