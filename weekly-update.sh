#!/usr/bin/env bash
set -euo pipefail

# Low-power weekly full update for the Global Skills Hub (macOS + Linux).
# Upgrades all installed skill dependencies, pulls the hub repo, refreshes all
# external upstream skills, re-runs CLI skill setups (e.g. rex skill setup),
# and re-links global agent directories.
#
# Usage:
#   ./weekly-update.sh             # Silent background run (logs to ~/.local/state/skills-hub/weekly-update.log)
#   ./weekly-update.sh --verbose   # Also print progress to stdout

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
export GIT_TERMINAL_PROMPT=0

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/skills-hub"
LOG_FILE="${STATE_DIR}/weekly-update.log"
LOCK_DIR="/tmp/skills-hub-weekly.lock"

VERBOSE=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --verbose) VERBOSE=1; shift ;;
    -h|--help) sed -n '3,11p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

mkdir -p "$STATE_DIR"

log_line() {
  local ts msg
  ts="$(date '+%Y-%m-%d %H:%M:%S')"
  msg="[${ts}] $*"
  printf '%s\n' "$msg" >> "$LOG_FILE"
  if [[ "$VERBOSE" -eq 1 ]]; then
    printf '%s\n' "$msg"
  fi
}

trim_log() {
  if [[ -f "$LOG_FILE" ]]; then
    local lines
    lines="$(wc -l < "$LOG_FILE" 2>/dev/null || echo 0)"
    if [[ "$lines" -gt 250 ]]; then
      tail -n 200 "$LOG_FILE" > "${LOG_FILE}.tmp" && mv "${LOG_FILE}.tmp" "$LOG_FILE"
    fi
  fi
}

# Portable atomic lock with stale-PID recovery
if ! mkdir "$LOCK_DIR" 2>/dev/null; then
  if [[ -f "${LOCK_DIR}/pid" ]]; then
    OLD_PID="$(cat "${LOCK_DIR}/pid" 2>/dev/null || true)"
    if [[ -n "$OLD_PID" ]] && ! kill -0 "$OLD_PID" 2>/dev/null; then
      rm -rf "$LOCK_DIR"
      mkdir "$LOCK_DIR" 2>/dev/null || exit 0
    else
      exit 0
    fi
  else
    exit 0
  fi
fi
printf '%s\n' "$$" > "${LOCK_DIR}/pid"
trap 'rm -rf "$LOCK_DIR"; trim_log' EXIT

LOW_POWER_PREFIX=(nice -n 19)
if command -v ionice >/dev/null 2>&1; then
  LOW_POWER_PREFIX=(ionice -c 3 nice -n 19)
fi

log_line "weekly update started"

# 1. Upgrade all installed dependencies declared in skills.json
UP_SUMMARY="skipped"
if command -v python3 >/dev/null 2>&1 && [[ -f "${REPO_DIR}/scripts/manage-deps.py" ]]; then
  UP_ARGS=(--repo-root "$REPO_DIR" upgrade-all)
  if [[ "$VERBOSE" -eq 0 ]]; then
    UP_ARGS+=(--quiet --json)
    UP_SUMMARY="$("${LOW_POWER_PREFIX[@]}" python3 "${REPO_DIR}/scripts/manage-deps.py" "${UP_ARGS[@]}" 2>/dev/null || echo '{"error":true}')"
  else
    "${LOW_POWER_PREFIX[@]}" python3 "${REPO_DIR}/scripts/manage-deps.py" "${UP_ARGS[@]}" || true
    UP_SUMMARY="completed (verbose)"
  fi
fi

# 2. Refresh hub repo, all upstream external skills, CLI skill setups, and re-link globals
SYNC_ARGS=(--force)
[[ "$VERBOSE" -eq 1 ]] && SYNC_ARGS+=(--verbose)
"${LOW_POWER_PREFIX[@]}" "${REPO_DIR}/sync-skills.sh" "${SYNC_ARGS[@]}" || true

log_line "weekly update complete: deps=${UP_SUMMARY}"
