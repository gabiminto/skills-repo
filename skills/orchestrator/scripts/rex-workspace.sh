#!/usr/bin/env bash
set -euo pipefail

# Standardized 3-tab Rex workspace launcher + lead-pane swapper (macOS + Linux).
#
# Layout created in the current (or named) Rex session:
#   Tab 1 ("Orchestrator"):
#     - Left (54% x 100%)      : Active lead orchestrator (opencode or agy)
#     - Top-right (46% x 56%)  : Secondary orchestrator (agy or opencode)
#     - Bottom-right (46% x 44%): Empty interactive shell ($SHELL)
#   Tab 2 ("<Project> Audit"):
#     - Left (52% x 100%)      : Supervisor + watchdog stream
#     - Top-right (48% x 55%)  : Progress Update Server (verbose CLI + web dashboard)
#     - Bottom-right (48% x 45%): CodexBar live cards (60s refresh)
#   Tab 3+ ("Subagents"):
#     - Managed dynamically by rex-pane-manager.py (max 10 panes/tab, compact zone
#       for sub-subagents, non-uniform splits, 10m auto-close)
#
# Usage:
#   bash scripts/rex-workspace.sh init --dir /path/to/project [--project MyApp] [--lead opencode|agy] [--run-dir .opencode-orch/<run-id>]
#   bash scripts/rex-workspace.sh swap-lead [--dir /path/to/project] [--run-dir .opencode-orch/<run-id>]

export PATH="/opt/homebrew/bin:/usr/local/bin:/home/linuxbrew/.linuxbrew/bin:$HOME/.local/bin:$HOME/.opencode/bin:$PATH"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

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

parse_block_id() {
  python3 -c '
import json, sys
try:
    d = json.loads(sys.stdin.read())
    bids = d.get("block_ids") or []
    print(bids[0] if bids else (d.get("block_id") or d.get("id") or ""))
except Exception:
    print("")
'
}

parse_window_id() {
  python3 -c '
import json, sys
try:
    print(json.loads(sys.stdin.read()).get("window_id", ""))
except Exception:
    print("")
'
}

set_window_label() {
  local win_id="$1"
  local label="$2"
  [[ -n "$win_id" && -n "$label" ]] || return 0
  if "$REX_BIN" window rename ${SESSION_ARGS[@]+"${SESSION_ARGS[@]}"} "$win_id" "$label" >/dev/null 2>&1; then
    return 0
  fi
  local lua
  lua="$(python3 -c 'import json, sys; print(f"rex.session.set_window_label{{ window_id = {json.dumps(sys.argv[1])}, label = {json.dumps(sys.argv[2])} }}")' "$win_id" "$label")"
  "$REX_BIN" do ${SESSION_ARGS[@]+"${SESSION_ARGS[@]}"} -e "$lua" >/dev/null 2>&1 || true
}

REX_BIN="$(find_rex || true)"
if [[ -z "$REX_BIN" ]]; then
  echo "Error: rex CLI not found on PATH." >&2
  exit 127
fi

ACTION="${1:-}"
if [[ -z "$ACTION" || "$ACTION" == "-h" || "$ACTION" == "--help" ]]; then
  sed -n '4,23p' "$0"
  exit 0
fi
shift

PROJECT_DIR="$PWD"
PROJECT_NAME=""
LEAD="opencode"
RUN_DIR=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dir|-c)     PROJECT_DIR="$2"; shift 2 ;;
    --project|-p) PROJECT_NAME="$2"; shift 2 ;;
    --lead)       LEAD="$2"; shift 2 ;;
    --run-dir)    RUN_DIR="$2"; shift 2 ;;
    *)            echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

PROJECT_DIR="$(cd "$PROJECT_DIR" && pwd)"
if [[ -z "$PROJECT_NAME" ]]; then
  PROJECT_NAME="$(basename "$PROJECT_DIR")"
fi

STATE_DIR="${RUN_DIR:-${PROJECT_DIR}/.opencode-orch}"
mkdir -p "$STATE_DIR"
WS_STATE="${STATE_DIR}/rex-workspace.json"
USER_SHELL="${SHELL:-/bin/bash}"

SESSION_ARGS=()
SESSION_TARGET="${REX_SESSION:-${REX_BLOCK:-}}"
if [[ -n "$SESSION_TARGET" ]]; then
  SESSION_ARGS=(-s "$SESSION_TARGET")
fi

launch_orchestrator_tab() {
  local lead_tool="$1"
  local left_cmd left_label right_cmd right_label
  if [[ "$lead_tool" == "agy" ]]; then
    left_cmd="agy"
    left_label="Antigravity (Lead) · ${PROJECT_NAME}"
    right_cmd="opencode"
    right_label="OpenCode · ${PROJECT_NAME}"
  else
    left_cmd="opencode"
    left_label="OpenCode (Lead) · ${PROJECT_NAME}"
    right_cmd="agy"
    right_label="Antigravity · ${PROJECT_NAME}"
  fi

  local left_json left_id win_id right_json right_id shell_json shell_id
  left_json="$("$REX_BIN" run ${SESSION_ARGS[@]+"${SESSION_ARGS[@]}"} --label "$left_label" --focus=true -c "$PROJECT_DIR" --json -- "$left_cmd")"
  left_id="$(printf '%s' "$left_json" | parse_block_id)"
  win_id="$(printf '%s' "$left_json" | parse_window_id)"
  set_window_label "$win_id" "Orchestrator"

  right_json="$("$REX_BIN" split ${SESSION_ARGS[@]+"${SESSION_ARGS[@]}"} -b "$left_id" --split right --ratio 46 --label "$right_label" --focus=false -c "$PROJECT_DIR" --json -- "$right_cmd")"
  right_id="$(printf '%s' "$right_json" | parse_block_id)"

  shell_json="$("$REX_BIN" split ${SESSION_ARGS[@]+"${SESSION_ARGS[@]}"} -b "$right_id" --split below --ratio 44 --label "Shell · ${PROJECT_NAME}" --focus=false -c "$PROJECT_DIR" --json -- "$USER_SHELL")"
  shell_id="$(printf '%s' "$shell_json" | parse_block_id)"

  python3 - "$WS_STATE" "$PROJECT_NAME" "$PROJECT_DIR" "$lead_tool" "$left_id" "$right_id" "$shell_id" <<'PY'
import json, sys
path, proj, pdir, lead, lid, rid, sid = sys.argv[1:8]
data = {}
try:
    data = json.loads(open(path).read())
except Exception:
    pass
data.update({
    "project": proj,
    "project_dir": pdir,
    "lead": lead,
    "orchestrator_blocks": {"left": lid, "top_right": rid, "bottom_right": sid},
})
with open(path, "w") as f:
    json.dump(data, f, indent=2)
    f.write("\n")
PY
  echo "Opened Orchestrator tab (lead=${lead_tool}): left=${left_id}, top-right=${right_id}, shell=${shell_id}"
}

launch_audit_tab() {
  local run_dir_abs="$1"
  local sup_cmd
  if [[ -f "${run_dir_abs}/watchdog.py" ]]; then
    sup_cmd="python3 ${run_dir_abs}/watchdog.py"
  elif [[ -f "${run_dir_abs}/supervisor.log" ]]; then
    sup_cmd="tail -f ${run_dir_abs}/supervisor.log"
  else
    sup_cmd="$USER_SHELL"
  fi

  local sup_json sup_id audit_win_id srv_json srv_id ou_json ou_id ou_cmd
  sup_json="$("$REX_BIN" run ${SESSION_ARGS[@]+"${SESSION_ARGS[@]}"} --label "${PROJECT_NAME} Supervisor" --focus=false -c "$PROJECT_DIR" --keep-open --json -- bash -lc "$sup_cmd")"
  sup_id="$(printf '%s' "$sup_json" | parse_block_id)"
  audit_win_id="$(printf '%s' "$sup_json" | parse_window_id)"
  set_window_label "$audit_win_id" "${PROJECT_NAME} Audit"

  srv_json="$("$REX_BIN" split ${SESSION_ARGS[@]+"${SESSION_ARGS[@]}"} -b "$sup_id" --split right --ratio 48 --label "${PROJECT_NAME} Progress Dashboard" --focus=false -c "$run_dir_abs" --keep-open --json -- python3 "${SCRIPT_DIR}/progress-server.py" --run-dir "$run_dir_abs")"
  srv_id="$(printf '%s' "$srv_json" | parse_block_id)"

  local cb_provider="${CODEXBAR_PROVIDER:-codex}"
  if command -v codexbar >/dev/null 2>&1; then
    if command -v watch >/dev/null 2>&1; then
      ou_cmd="CODEXBAR_DISABLE_KEYCHAIN_ACCESS=1 watch -c -n 60 codexbar cards --provider ${cb_provider}"
    else
      ou_cmd="while true; do clear; CODEXBAR_DISABLE_KEYCHAIN_ACCESS=1 codexbar cards --provider ${cb_provider} || true; sleep 60; done"
    fi
  else
    ou_cmd="echo 'codexbar not installed'; exec $USER_SHELL"
  fi
  ou_json="$("$REX_BIN" split ${SESSION_ARGS[@]+"${SESSION_ARGS[@]}"} -b "$srv_id" --split below --ratio 45 --label "CodexBar · ${PROJECT_NAME}" --focus=false -c "$PROJECT_DIR" --json -- bash -lc "$ou_cmd")"
  ou_id="$(printf '%s' "$ou_json" | parse_block_id)"

  echo "Opened ${PROJECT_NAME} Audit tab: supervisor=${sup_id}, server=${srv_id}, codexbar=${ou_id}"
}

case "$ACTION" in
  init)
    launch_orchestrator_tab "$LEAD"
    if [[ -n "$RUN_DIR" ]]; then
      mkdir -p "$RUN_DIR"
      launch_audit_tab "$(cd "$RUN_DIR" && pwd)"
    else
      launch_audit_tab "$STATE_DIR"
    fi
    ;;

  swap-lead)
    CURRENT_LEAD="opencode"
    if [[ -f "$WS_STATE" ]]; then
      CURRENT_LEAD="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1])).get("lead", "opencode"))' "$WS_STATE" 2>/dev/null || echo "opencode")"
    fi
    NEXT_LEAD="agy"
    [[ "$CURRENT_LEAD" == "agy" ]] && NEXT_LEAD="opencode"
    echo "Swapping active lead on Orchestrator tab: ${CURRENT_LEAD} -> ${NEXT_LEAD}"
    launch_orchestrator_tab "$NEXT_LEAD"
    ;;

  *)
    echo "Unknown action: $ACTION (expected: init or swap-lead)" >&2
    exit 2
    ;;
esac
