#!/usr/bin/env bash
set -euo pipefail

# Ultra-low-power headless 5-hour sync for the Global Skills Hub (macOS + Linux).
# Designed to run from crontab (every 5 hours) or LaunchAgent with zero resident daemon.
#
# What it does:
#   1. Ensures the weekly full-update schedule (weekly-update.sh) is registered.
#   2. Pulls this hub repo (git pull --ff-only if working tree is clean).
#   3. Delta-only dependency check: ONLY installs newly added dependencies or removes
#      dropped hub-installed dependencies in skills.json — NEVER reverifies unchanged deps.
#   4. Refreshes all external upstream skills declared in skills.json (shallow git fetch).
#   5. Re-links global agent directories only when something changed (or --force).
#
# Usage:
#   ./sync-skills.sh             # Silent background sync (logs to ~/.local/state/skills-hub/sync.log)
#   ./sync-skills.sh --verbose   # Also print progress to stdout
#   ./sync-skills.sh --force     # Always re-link global directories even if no upstream change

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
export GIT_TERMINAL_PROMPT=0

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/skills-hub"
LOG_FILE="${STATE_DIR}/sync.log"
LOCK_DIR="/tmp/skills-hub-sync.lock"

VERBOSE=0
FORCE=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --verbose) VERBOSE=1; shift ;;
    --force) FORCE=1; shift ;;
    -h|--help) sed -n '3,19p' "$0"; exit 0 ;;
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

# Portable atomic lock with stale-PID recovery (macOS + Linux)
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

# Lower CPU/IO priority for minimum battery & power impact
LOW_POWER_PREFIX=(nice -n 19)
if command -v ionice >/dev/null 2>&1; then
  LOW_POWER_PREFIX=(ionice -c 3 nice -n 19)
fi

# 1. Ensure the weekly full update script is scheduled (idempotent, fast check)
if [[ -x "${REPO_DIR}/setup-autosync.sh" ]]; then
  "${REPO_DIR}/setup-autosync.sh" --ensure-weekly --quiet 2>/dev/null || true
fi

HUB_CHANGED=0
HUB_STATUS="up-to-date"

# 2. Refresh hub repo safely (skip pull if local edits exist)
if git -C "$REPO_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  if "${LOW_POWER_PREFIX[@]}" git -C "$REPO_DIR" fetch --quiet origin 2>/dev/null; then
    LOCAL_HEAD="$(git -C "$REPO_DIR" rev-parse HEAD 2>/dev/null || true)"
    UPSTREAM_HEAD="$(git -C "$REPO_DIR" rev-parse '@{u}' 2>/dev/null || true)"
    if [[ -n "$UPSTREAM_HEAD" && "$LOCAL_HEAD" != "$UPSTREAM_HEAD" ]]; then
      if [[ -z "$(git -C "$REPO_DIR" status --porcelain 2>/dev/null)" ]]; then
        if "${LOW_POWER_PREFIX[@]}" git -C "$REPO_DIR" pull --ff-only --quiet 2>/dev/null; then
          HUB_CHANGED=1
          HUB_STATUS="updated"
        else
          HUB_STATUS="pull-failed"
        fi
      else
        HUB_STATUS="dirty-skipped"
      fi
    fi
  else
    HUB_STATUS="offline-skipped"
  fi
fi

# 3. Delta-only dependency check (ONLY added/removed deps in skills.json; zero cost if unchanged)
DEPS_CHANGED=0
DEPS_ADDED=0
DEPS_REMOVED=0
if command -v python3 >/dev/null 2>&1 && [[ -f "${REPO_DIR}/scripts/manage-deps.py" ]]; then
  DEP_JSON="$("${LOW_POWER_PREFIX[@]}" python3 "${REPO_DIR}/scripts/manage-deps.py" \
    --repo-root "$REPO_DIR" sync-delta --quiet --json 2>/dev/null || true)"
  if [[ -n "$DEP_JSON" ]]; then
    read -r DEPS_CHANGED DEPS_ADDED DEPS_REMOVED < <(
      python3 -c '
import json, sys
try:
    d = json.loads(sys.argv[1])
    print(1 if d.get("changed") else 0, len(d.get("added", [])), len(d.get("removed", [])))
except Exception:
    print(0, 0, 0)
' "$DEP_JSON"
    )
  fi
fi

# 4. Refresh external skills from skills.json
# Skip re-running CLI installers (e.g. rex skill setup) on routine 5h ticks unless --force (weekly update)
EXT_CHANGED=0
EXT_COUNT=0
EXT_WARNINGS=0

if command -v python3 >/dev/null 2>&1 && [[ -f "${REPO_DIR}/scripts/sync-external.py" ]]; then
  EXT_ARGS=(--repo-root "$REPO_DIR" sync --offline-ok --quiet --json)
  if [[ "$FORCE" -eq 0 ]]; then
    EXT_ARGS+=(--skip-commands)
  fi
  SYNC_JSON="$("${LOW_POWER_PREFIX[@]}" python3 "${REPO_DIR}/scripts/sync-external.py" "${EXT_ARGS[@]}" 2>/dev/null || true)"
  if [[ -n "$SYNC_JSON" ]]; then
    read -r EXT_CHANGED EXT_COUNT EXT_WARNINGS < <(
      python3 -c '
import json, sys
try:
    d = json.loads(sys.argv[1])
    print(1 if d.get("changed") else 0, d.get("resolved_count", 0), d.get("warnings", 0))
except Exception:
    print(0, 0, 0)
' "$SYNC_JSON"
    )
  fi
fi

# 5. Re-link global agent skill directories only when something changed (or --force)
RELINKED="no"
if [[ "$HUB_CHANGED" -eq 1 || "$EXT_CHANGED" -eq 1 || "$DEPS_CHANGED" -eq 1 || "$FORCE" -eq 1 ]]; then
  INSTALL_FLAGS=(--skip-deps --skip-external --offline-ok)
  if [[ "$VERBOSE" -eq 0 ]]; then
    INSTALL_FLAGS+=(--quiet)
  fi
  "${LOW_POWER_PREFIX[@]}" "${REPO_DIR}/install.sh" "${INSTALL_FLAGS[@]}"
  RELINKED="yes"
fi

log_line "sync complete: hub=${HUB_STATUS} deps_added=${DEPS_ADDED} deps_removed=${DEPS_REMOVED} external_changed=${EXT_CHANGED} external_skills=${EXT_COUNT} warnings=${EXT_WARNINGS} relinked=${RELINKED}"
