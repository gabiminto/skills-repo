#!/usr/bin/env bash
set -euo pipefail

# Cross-platform scheduler for skills-repo (macOS + Linux, including Arch / Pond OS).
# Sets up TWO zero-daemon, low-power scheduled jobs:
#   1. 5-hour delta sync  (`sync-skills.sh`): refreshes repo, upstream skills, and added/removed deps.
#   2. Weekly full update (`weekly-update.sh`): upgrades all installed dependencies + full skill sync.
#
# Backends:
#   - auto (default): uses crontab if available; falls back to systemd --user timers on Linux
#                     (handy for Arch / Pond OS where cronie isn't installed by default).
#   - --cron        : force crontab (`0 */5 * * *` and `0 3 * * 0`)
#   - --systemd     : force Linux systemd --user timers (Nice=19, IOSchedulingClass=idle, Persistent=true)
#   - --launchd     : force macOS LaunchAgents (ProcessType=Background, LowPriorityIO=true)
#
# Usage:
#   ./setup-autosync.sh --install [--cron|--systemd|--launchd]
#   ./setup-autosync.sh --ensure-weekly [--quiet]
#   ./setup-autosync.sh --uninstall
#   ./setup-autosync.sh --status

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

SYSTEMD_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
SYSTEMD_SYNC_UNIT="skills-hub-sync"
SYSTEMD_WEEKLY_UNIT="skills-hub-weekly"

STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/skills-hub"
SYNC_LOG="${STATE_DIR}/sync.log"
WEEKLY_LOG="${STATE_DIR}/weekly-update.log"

ACTION="install"
BACKEND="auto"
QUIET=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --install) ACTION="install"; shift ;;
    --ensure-weekly) ACTION="ensure-weekly"; shift ;;
    --uninstall) ACTION="uninstall"; shift ;;
    --status) ACTION="status"; shift ;;
    --cron) BACKEND="cron"; shift ;;
    --systemd) BACKEND="systemd"; shift ;;
    --launchd) BACKEND="launchd"; shift ;;
    --quiet) QUIET=1; shift ;;
    -h|--help) sed -n '4,21p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

log() {
  if [[ "$QUIET" -eq 0 ]]; then
    echo "$@"
  fi
}

chmod +x "$SYNC_SCRIPT" "$WEEKLY_SCRIPT"

resolve_backend() {
  if [[ "$BACKEND" != "auto" ]]; then
    echo "$BACKEND"
    return 0
  fi
  if command -v crontab >/dev/null 2>&1; then
    echo "cron"
  elif [[ "$(uname -s)" == "Linux" ]] && command -v systemctl >/dev/null 2>&1; then
    echo "systemd"
  elif [[ "$(uname -s)" == "Darwin" ]]; then
    echo "launchd"
  else
    echo "none"
  fi
}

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
  command -v crontab >/dev/null 2>&1 || return 0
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

write_systemd_timer() {
  local unit="$1"
  local desc="$2"
  local script_path="$3"
  local on_calendar="$4"
  mkdir -p "$SYSTEMD_DIR"
  cat > "${SYSTEMD_DIR}/${unit}.service" <<EOF
[Unit]
Description=${desc}

[Service]
Type=oneshot
Nice=19
IOSchedulingClass=idle
ExecStart=/bin/bash "${script_path}"
EOF
  cat > "${SYSTEMD_DIR}/${unit}.timer" <<EOF
[Unit]
Description=Timer for ${desc}

[Timer]
OnCalendar=${on_calendar}
Persistent=true
RandomizedDelaySec=120

[Install]
WantedBy=timers.target
EOF
  systemctl --user daemon-reload
  systemctl --user enable --now "${unit}.timer" >/dev/null
}

remove_systemd() {
  if command -v systemctl >/dev/null 2>&1; then
    for u in "$SYSTEMD_SYNC_UNIT" "$SYSTEMD_WEEKLY_UNIT"; do
      if [[ -f "${SYSTEMD_DIR}/${u}.timer" || -f "${SYSTEMD_DIR}/${u}.service" ]]; then
        systemctl --user disable --now "${u}.timer" >/dev/null 2>&1 || true
        rm -f "${SYSTEMD_DIR}/${u}.timer" "${SYSTEMD_DIR}/${u}.service"
      fi
    done
    systemctl --user daemon-reload >/dev/null 2>&1 || true
  fi
}

case "$ACTION" in
  install)
    CHOSEN="$(resolve_backend)"
    case "$CHOSEN" in
      launchd)
        if [[ "$(uname -s)" != "Darwin" ]]; then
          echo "--launchd is only supported on macOS. Use --cron or --systemd on Linux." >&2
          exit 2
        fi
        remove_cron_markers
        write_launchd_interval "$PLIST_SYNC_LABEL" "$PLIST_SYNC_PATH" "$SYNC_SCRIPT" 18000
        write_launchd_interval "$PLIST_WEEKLY_LABEL" "$PLIST_WEEKLY_PATH" "$WEEKLY_SCRIPT" 604800
        log "Installed low-power macOS LaunchAgents:"
        log "  - 5-hour sync  (18000s):  ${PLIST_SYNC_PATH}"
        log "  - Weekly update (604800s): ${PLIST_WEEKLY_PATH}"
        ;;

      systemd)
        if [[ "$(uname -s)" != "Linux" ]] || ! command -v systemctl >/dev/null 2>&1; then
          echo "--systemd requires Linux with systemd user timers." >&2
          exit 2
        fi
        remove_cron_markers
        write_systemd_timer "$SYSTEMD_SYNC_UNIT" "skills-repo 5-hour delta sync" "$SYNC_SCRIPT" "*-*-* 00/5:00:00"
        write_systemd_timer "$SYSTEMD_WEEKLY_UNIT" "skills-repo weekly full update" "$WEEKLY_SCRIPT" "Sun *-*-* 03:00:00"
        log "Installed low-power Linux systemd --user timers:"
        log "  - 5-hour sync:   ${SYSTEMD_SYNC_UNIT}.timer"
        log "  - Weekly update: ${SYSTEMD_WEEKLY_UNIT}.timer (Sundays 03:00)"
        ;;

      cron)
        remove_launchd
        remove_systemd
        upsert_cron_line "$CRON_SYNC_MARKER" "${CRON_SYNC_EXPR} /bin/bash \"${SYNC_SCRIPT}\" >/dev/null 2>&1 ${CRON_SYNC_MARKER}"
        upsert_cron_line "$CRON_WEEKLY_MARKER" "${CRON_WEEKLY_EXPR} /bin/bash \"${WEEKLY_SCRIPT}\" >/dev/null 2>&1 ${CRON_WEEKLY_MARKER}"
        log "Installed crontab schedules:"
        log "  - 5-hour sync:   ${CRON_SYNC_EXPR} ${SYNC_SCRIPT}"
        log "  - Weekly update: ${CRON_WEEKLY_EXPR} ${WEEKLY_SCRIPT} (Sundays 03:00)"
        ;;

      *)
        echo "No supported scheduler found (checked crontab, systemd --user, launchd)." >&2
        exit 1
        ;;
    esac
    log "Logs: ${SYNC_LOG} & ${WEEKLY_LOG}"
    ;;

  ensure-weekly)
    if [[ "$(uname -s)" == "Darwin" && -f "$PLIST_SYNC_PATH" ]]; then
      if [[ ! -f "$PLIST_WEEKLY_PATH" ]]; then
        write_launchd_interval "$PLIST_WEEKLY_LABEL" "$PLIST_WEEKLY_PATH" "$WEEKLY_SCRIPT" 604800
        log "Auto-registered weekly LaunchAgent (${PLIST_WEEKLY_PATH})."
      fi
    elif [[ "$(uname -s)" == "Linux" && -f "${SYSTEMD_DIR}/${SYSTEMD_SYNC_UNIT}.timer" ]]; then
      if [[ ! -f "${SYSTEMD_DIR}/${SYSTEMD_WEEKLY_UNIT}.timer" ]]; then
        write_systemd_timer "$SYSTEMD_WEEKLY_UNIT" "skills-repo weekly full update" "$WEEKLY_SCRIPT" "Sun *-*-* 03:00:00"
        log "Auto-registered weekly systemd timer (${SYSTEMD_WEEKLY_UNIT}.timer)."
      fi
    elif command -v crontab >/dev/null 2>&1; then
      if ! crontab -l 2>/dev/null | grep -Fq "$CRON_WEEKLY_MARKER"; then
        upsert_cron_line "$CRON_WEEKLY_MARKER" "${CRON_WEEKLY_EXPR} /bin/bash \"${WEEKLY_SCRIPT}\" >/dev/null 2>&1 ${CRON_WEEKLY_MARKER}"
        log "Auto-registered weekly crontab job (${CRON_WEEKLY_EXPR} ${WEEKLY_SCRIPT})."
      fi
    elif [[ "$(uname -s)" == "Linux" ]] && command -v systemctl >/dev/null 2>&1; then
      if [[ ! -f "${SYSTEMD_DIR}/${SYSTEMD_WEEKLY_UNIT}.timer" ]]; then
        write_systemd_timer "$SYSTEMD_WEEKLY_UNIT" "skills-repo weekly full update" "$WEEKLY_SCRIPT" "Sun *-*-* 03:00:00"
        log "Auto-registered weekly systemd timer (${SYSTEMD_WEEKLY_UNIT}.timer)."
      fi
    fi
    ;;

  uninstall)
    remove_cron_markers
    remove_launchd
    remove_systemd
    log "Removed skills-repo 5-hour sync and weekly update schedules."
    ;;

  status)
    echo "=== Crontab ==="
    if command -v crontab >/dev/null 2>&1; then
      crontab -l 2>/dev/null | grep -E "skills-hub-(autosync|weekly-update)" || echo "(no skills-repo crontab jobs)"
    else
      echo "(crontab not installed)"
    fi
    if [[ "$(uname -s)" == "Linux" ]] && command -v systemctl >/dev/null 2>&1; then
      echo "=== Linux systemd --user timers ==="
      systemctl --user list-timers --all "skills-hub-*" --no-pager 2>/dev/null || echo "(no systemd timers)"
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
