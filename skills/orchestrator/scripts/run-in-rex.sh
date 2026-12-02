#!/usr/bin/env bash
set -euo pipefail

# Run a command inside a priority-weighted pane on the `Subagents` Rex tab
# (via rex-pane-manager.py, max 10 panes/tab, compact zone for depth>=2,
# 10-minute auto-close after finish), or fall back seamlessly to direct execution.
#
# Usage:
#   bash scripts/run-in-rex.sh --label "OpenCode: orch-sol" [--cwd /path] [--log /path/to/out.log] \
#     [--priority critical|high|normal|low] [--category deep|standard|review|quick] [--depth 1] \
#     [--run-dir .opencode-orch/<run-id>] [--close-after 600] [--rex|--no-rex] -- <cmd...>

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

LABEL="Orchestrator Agent"
WORK_DIR="$PWD"
LOG_FILE=""
USE_REX="auto"
PRIORITY=""
CATEGORY=""
DEPTH="1"
RUN_DIR=""
CLOSE_AFTER="600"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --label)       LABEL="$2"; shift 2 ;;
    --cwd|-c)      WORK_DIR="$2"; shift 2 ;;
    --log)         LOG_FILE="$2"; shift 2 ;;
    --priority)    PRIORITY="$2"; shift 2 ;;
    --category)    CATEGORY="$2"; shift 2 ;;
    --depth)       DEPTH="$2"; shift 2 ;;
    --run-dir)     RUN_DIR="$2"; shift 2 ;;
    --close-after) CLOSE_AFTER="$2"; shift 2 ;;
    --rex)         USE_REX="true"; shift ;;
    --no-rex)      USE_REX="false"; shift ;;
    --)            shift; break ;;
    *)             echo "Unknown argument: $1" >&2; exit 2 ;;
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
  [[ -n "${REX_SESSION:-}${REX_BLOCK:-}" ]] && return 0
  "$bin" ls >/dev/null 2>&1 || "$bin" block ls >/dev/null 2>&1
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

if [[ "$SHOULD_USE_REX" == "true" && -f "${SCRIPT_DIR}/rex-pane-manager.py" ]] && command -v python3 >/dev/null 2>&1; then
  MGR_ARGS=(
    spawn
    --label "$LABEL"
    --cwd "$WORK_DIR"
    --depth "$DEPTH"
    --close-after "$CLOSE_AFTER"
    --wait
  )
  [[ -n "$PRIORITY" ]] && MGR_ARGS+=(--priority "$PRIORITY")
  [[ -n "$CATEGORY" ]] && MGR_ARGS+=(--category "$CATEGORY")
  [[ -n "$RUN_DIR" ]]  && MGR_ARGS+=(--run-dir "$RUN_DIR")
  [[ -n "$LOG_FILE" ]] && MGR_ARGS+=(--log "$LOG_FILE")
  set +e
  python3 "${SCRIPT_DIR}/rex-pane-manager.py" "${MGR_ARGS[@]}" -- "$@"
  rc=$?
  set -e
  # Exit 125 signals Rex pane launch wasn't possible -> fall through to direct execution
  if [[ "$rc" -ne 125 ]]; then
    exit "$rc"
  fi
fi

cd "$WORK_DIR"
if [[ -n "$LOG_FILE" ]]; then
  mkdir -p "$(dirname "$LOG_FILE")"
  "$@" 2>&1 | tee "$LOG_FILE"
else
  exec "$@"
fi
