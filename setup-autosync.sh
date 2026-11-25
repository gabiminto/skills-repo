#!/usr/bin/env bash
set -euo pipefail

# Cross-platform scheduler for Global Skills Hub (macOS + Linux).
# Sets up TWO zero-daemon, low-power scheduled jobs:
#   1. 5-hour delta sync  (`0 */5 * * *` -> sync-skills.sh): refreshes repo, upstream skills, and added/removed deps.
#   2. Weekly full update (`0 3 * * 0`   -> weekly-update.sh): upgrades all installed dependencies + full skill sync.
#
# Usage:
#   ./setup-autosync.sh --install             # Install 5-hour + weekly crontab jobs (default on macOS + Linux)
#   ./setup-autosync.sh --install --launchd   # macOS LaunchAgents alternative (Background + LowPriorityIO)
#   ./setup-autosync.sh --ensure-weekly       # Ensure weekly update job exists (auto-called by sync-skills.sh)
#   ./setup-autosync.sh --uninstall           # Remove both scheduled jobs (cron + launchd if present)
#   ./setup-autosync.sh --status              # Show schedule status and recent logs

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SYNC_SCRIPT="${REPO_DIR}/sync-skills.sh"
WEEKLY_SCRIPT="${REPO_DIR}/weekly-update.sh"

CRON_SYNC_MARKER="# skills-hub-autosync"
CRON_WEEKLY_MARKER="# skills-hub-weekly-update"
CRON_SYNC_EXPR="0 */5 * * *"
CRON_WEEKLY_EXPR="0 3 * * 0"

PLIST_SYNC_LABEL="com.skills-hub.autosync"
PLIST_WEEKLY_LABEL="com.skills-hub.weekly-update"
PLIST_SYNC_PATH="${HOME}/Library/LaunchAgents/${PLIST_SYNC_LABEL}.plist"
PLIST_WEEKLY_PATH="${HOME}/Library/LaunchAgents/${PLIST_WEEKLY_LABEL}.plist"

STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/skills-hub"
SYNC_LOG="${STATE_DIR}/sync.log"
WEEKLY_LOG="${STATE_DIR}/weekly-update.log"

ACTION="install"
BACKEND="cron"
QUIET=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --install) ACTION="install"; shift ;;
    --ensure-weekly) ACTION="ensure-weekly"; shift ;;
    --uninstall) ACTION="uninstall"; shift ;;
    --status) ACTION="status"; shift ;;
    --cron) BACKEND="cron"; shift ;;
    --launchd) BACKEND="launchd"; shift ;;
    --quiet) QUIET=1; shift ;;
    -h|--help) sed -n '3,16p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

log() {
  [[ "$QUIET" -eq 0 ]] && echo "$@"
}

chmod +x "$SYNC_SCRIPT" "$WEEKLY_SCRIPT"

upsert_cron_line() {
  local marker="$1"
  local line="$2"
  local current filtered
  current="$(crontab -l 2>/dev/null || true)"
  filtered="$(printf '%s\n' "$current" | grep -v "$marker" || true)"
  if [[ -n "$filtered" ]]; then
    printf '%s\n%s\n' "$filtered" "$line" | crontab -
  else
    printf '%s\n' "$line" | crontab -
  fi
}

remove_cron_markers() {
  local current filtered
  current="$(crontab -l 2>/dev/null || true)"
  [[ -n "$current" ]] || return 0
  filtered="$(printf '%s\n' "$current" | grep -v "$CRON_SYNC_MARKER" | grep -v "$CRON_WEEKLY_MARKER" || true)"
  if [[ -z "$filtered" ]]; then
    crontab -r 2>/dev/null || true
  else
    printf '%s\n' "$filtered" | crontab -
  fi
}

write_launchd_interval() {
  local label="$1"
  local plist_path="$2"
  local script_path="$3"
  local interval="$4"
  mkdir -p "$(dirname "$plist_path")"
  cat > "$plist_path" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${label}</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>${script_path}</string>
  </array>
  <key>StartInterval</key>
  <integer>${interval}</integer>
  <key>ProcessType</key>
  <string>Background</string>
  <key>LowPriorityIO</key>
  <true/>
  <key>LowPriorityBackgroundIO</key>
  <true/>
  <key>RunAtLoad</key>
  <false/>
</dict>
</plist>
EOF
  launchctl unload "$plist_path" 2>/dev/null || true
  launchctl load "$plist_path"
}

remove_launchd() {
  for p in "$PLIST_SYNC_PATH" "$PLIST_WEEKLY_PATH"; do
    if [[ -f "$p" ]]; then
      launchctl unload "$p" 2>/dev/null || true
      rm -f "$p"
    fi
  done
}

case "$ACTION" in
  install)
    if [[ "$BACKEND" == "launchd" ]]; then
      if [[ "$(uname -s)" != "Darwin" ]]; then
        echo "--launchd is only supported on macOS. Use --cron on Linux." >&2
        exit 2
      fi
      remove_cron_markers
      write_launchd_interval "$PLIST_SYNC_LABEL" "$PLIST_SYNC_PATH" "$SYNC_SCRIPT" 18000
      write_launchd_interval "$PLIST_WEEKLY_LABEL" "$PLIST_WEEKLY_PATH" "$WEEKLY_SCRIPT" 604800
      log "Installed low-power macOS LaunchAgents:"
      log "  - 5-hour sync  (18000s):  ${PLIST_SYNC_PATH}"
      log "  - Weekly update (604800s): ${PLIST_WEEKLY_PATH}"
    else
      if ! command -v crontab >/dev/null 2>&1; then
        echo "crontab not found on this machine." >&2
        exit 1
      fi
      remove_launchd
      upsert_cron_line "$CRON_SYNC_MARKER" "${CRON_SYNC_EXPR} /bin/bash \"${SYNC_SCRIPT}\" >/dev/null 2>&1 ${CRON_SYNC_MARKER}"
      upsert_cron_line "$CRON_WEEKLY_MARKER" "${CRON_WEEKLY_EXPR} /bin/bash \"${WEEKLY_SCRIPT}\" >/dev/null 2>&1 ${CRON_WEEKLY_MARKER}"
      log "Installed crontab schedules:"
      log "  - 5-hour sync:   ${CRON_SYNC_EXPR} ${SYNC_SCRIPT}"
      log "  - Weekly update: ${CRON_WEEKLY_EXPR} ${WEEKLY_SCRIPT} (Sundays 03:00)"
    fi
    log "Logs: ${SYNC_LOG} & ${WEEKLY_LOG}"
    ;;

  ensure-weekly)
    # If launchd sync is active on macOS, ensure launchd weekly exists; otherwise ensure cron weekly exists
    if [[ "$(uname -s)" == "Darwin" && -f "$PLIST_SYNC_PATH" ]]; then
      if [[ ! -f "$PLIST_WEEKLY_PATH" ]]; then
        write_launchd_interval "$PLIST_WEEKLY_LABEL" "$PLIST_WEEKLY_PATH" "$WEEKLY_SCRIPT" 604800
        log "Auto-registered weekly LaunchAgent (${PLIST_WEEKLY_PATH})."
      fi
    elif command -v crontab >/dev/null 2>&1; then
      if ! crontab -l 2>/dev/null | grep -Fq "$CRON_WEEKLY_MARKER"; then
        upsert_cron_line "$CRON_WEEKLY_MARKER" "${CRON_WEEKLY_EXPR} /bin/bash \"${WEEKLY_SCRIPT}\" >/dev/null 2>&1 ${CRON_WEEKLY_MARKER}"
        log "Auto-registered weekly crontab job (${CRON_WEEKLY_EXPR} ${WEEKLY_SCRIPT})."
      fi
    fi
    ;;

  uninstall)
    remove_cron_markers
    remove_launchd
    log "Removed skills-hub 5-hour sync and weekly update schedules."
    ;;

  status)
    echo "=== Crontab ==="
    if command -v crontab >/dev/null 2>&1; then
      crontab -l 2>/dev/null | grep -E "skills-hub-(autosync|weekly-update)" || echo "(no skills-hub crontab jobs)"
    else
      echo "(crontab not installed)"
    fi
    if [[ "$(uname -s)" == "Darwin" ]]; then
      echo "=== macOS LaunchAgents ==="
      [[ -f "$PLIST_SYNC_PATH" ]] && echo "5-hour sync:   ${PLIST_SYNC_PATH}" || echo "5-hour sync:   (not installed)"
      [[ -f "$PLIST_WEEKLY_PATH" ]] && echo "Weekly update: ${PLIST_WEEKLY_PATH}" || echo "Weekly update: (not installed)"
    fi
    echo "=== Recent 5-Hour Sync Log (${SYNC_LOG}) ==="
    [[ -f "$SYNC_LOG" ]] && tail -n 5 "$SYNC_LOG" || echo "(no sync runs logged yet)"
    echo "=== Recent Weekly Update Log (${WEEKLY_LOG}) ==="
    [[ -f "$WEEKLY_LOG" ]] && tail -n 5 "$WEEKLY_LOG" || echo "(no weekly updates logged yet)"
    ;;
esac
