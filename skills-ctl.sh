#!/usr/bin/env bash
set -euo pipefail

# Manage custom skills, upstream external skills, and skill dependencies (macOS + Linux).
# Compatible with macOS Bash 3.2+ and Linux Bash 4/5+.
#
# Usage:
#   ./skills-ctl.sh list
#   ./skills-ctl.sh add <name> <git-url> [--subpath <path>] [--ref <branch>] [--collection]
#   ./skills-ctl.sh add-cmd <name> --check <binary> --cmd "<command>"
#   ./skills-ctl.sh remove <name> [--custom]
#   ./skills-ctl.sh new <name> [--description "<text>"]
#   ./skills-ctl.sh deps
#   ./skills-ctl.sh add-dep <name> [--check <bin>] [--brew <pkg>] [--npm <pkg>] [--install "<cmd>"] [--upgrade "<cmd>"] [--uninstall "<cmd>"] [--for "skill1,skill2"]
#   ./skills-ctl.sh remove-dep <name>
#   ./skills-ctl.sh update          # Run 5-hour delta sync (repo + external skills + added/removed deps)
#   ./skills-ctl.sh upgrade-all     # Run weekly full update (upgrade all deps + full skill sync)
#   ./skills-ctl.sh diagram [--open]# Launch standalone interactive architecture visualizer

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

usage() {
  sed -n '4,18p' "$0"
}

CMD="${1:-}"
if [[ -z "$CMD" || "$CMD" == "-h" || "$CMD" == "--help" ]]; then
  usage
  exit 0
fi
shift

case "$CMD" in
  list)
    python3 "${REPO_DIR}/scripts/sync-external.py" --repo-root "$REPO_DIR" manifest list
    echo ""
    python3 "${REPO_DIR}/scripts/manage-deps.py" --repo-root "$REPO_DIR" list
    echo ""
    python3 "${REPO_DIR}/scripts/manage-configs.py" --repo-root "$REPO_DIR" list
    ;;

  configs)
    python3 "${REPO_DIR}/scripts/manage-configs.py" --repo-root "$REPO_DIR" list
    ;;

  import-config)
    APP="${1:-all}"
    if [[ "$APP" != "opencode" && "$APP" != "openusage" && "$APP" != "all" ]]; then
      echo "Usage: ./skills-ctl.sh import-config <opencode|openusage|all> [--allow-secrets]" >&2
      exit 2
    fi
    [[ $# -gt 0 ]] && shift
    IMP_ARGS=(--repo-root "$REPO_DIR" import "$APP")
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --allow-secrets) IMP_ARGS+=(--allow-secrets); shift ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
      esac
    done
    python3 "${REPO_DIR}/scripts/manage-configs.py" "${IMP_ARGS[@]}"
    ;;

  deps)
    python3 "${REPO_DIR}/scripts/manage-deps.py" --repo-root "$REPO_DIR" list
    ;;

  add)
    NAME="${1:-}"
    REPO_URL="${2:-}"
    if [[ -z "$NAME" || -z "$REPO_URL" ]]; then
      echo "Usage: ./skills-ctl.sh add <name> <git-url> [--subpath <path>] [--ref <branch>] [--collection]" >&2
      exit 2
    fi
    shift 2
    SUBPATH="."
    REF="main"
    IS_COLLECTION=0
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --subpath) SUBPATH="${2:-.}"; shift 2 ;;
        --ref) REF="${2:-main}"; shift 2 ;;
        --collection) IS_COLLECTION=1; shift ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
      esac
    done
    ADD_ARGS=(--repo-root "$REPO_DIR" manifest add-git --name "$NAME" --repo "$REPO_URL" --ref "$REF" --subpath "$SUBPATH")
    if [[ "$IS_COLLECTION" -eq 1 ]]; then
      ADD_ARGS+=(--collection)
    fi
    python3 "${REPO_DIR}/scripts/sync-external.py" "${ADD_ARGS[@]}"
    "${REPO_DIR}/install.sh" --skip-deps
    ;;

  add-cmd)
    NAME="${1:-}"
    if [[ -z "$NAME" ]]; then
      echo "Usage: ./skills-ctl.sh add-cmd <name> --check <binary> --cmd \"<command>\"" >&2
      exit 2
    fi
    shift
    CHECK_CMD=""
    INSTALL_CMD=""
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --check) CHECK_CMD="${2:-}"; shift 2 ;;
        --cmd) INSTALL_CMD="${2:-}"; shift 2 ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
      esac
    done
    if [[ -z "$CHECK_CMD" || -z "$INSTALL_CMD" ]]; then
      echo "Both --check <binary> and --cmd \"<command>\" are required." >&2
      exit 2
    fi
    python3 "${REPO_DIR}/scripts/sync-external.py" --repo-root "$REPO_DIR" manifest add-cmd \
      --name "$NAME" --check-cmd "$CHECK_CMD" --install-cmd "$INSTALL_CMD"
    "${REPO_DIR}/install.sh" --skip-deps
    ;;

  remove)
    NAME="${1:-}"
    if [[ -z "$NAME" ]]; then
      echo "Usage: ./skills-ctl.sh remove <name> [--custom]" >&2
      exit 2
    fi
    shift
    REMOVE_CUSTOM=0
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --custom) REMOVE_CUSTOM=1; shift ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
      esac
    done
    if [[ "$REMOVE_CUSTOM" -eq 1 ]]; then
      if [[ ! -d "${REPO_DIR}/skills/${NAME}" ]]; then
        echo "Custom skill 'skills/${NAME}' does not exist." >&2
        exit 1
      fi
      rm -rf "${REPO_DIR}/skills/${NAME}"
      echo "Removed custom skill 'skills/${NAME}'."
      "${REPO_DIR}/install.sh" --skip-deps --skip-external
    else
      python3 "${REPO_DIR}/scripts/sync-external.py" --repo-root "$REPO_DIR" manifest remove --name "$NAME"
      "${REPO_DIR}/install.sh" --skip-deps --skip-external
    fi
    ;;

  new)
    NAME="${1:-}"
    if [[ -z "$NAME" ]]; then
      echo "Usage: ./skills-ctl.sh new <name> [--description \"<text>\"]" >&2
      exit 2
    fi
    shift
    DESC="Custom skill for ${NAME}."
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --description) DESC="${2:-$DESC}"; shift 2 ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
      esac
    done
    TARGET_DIR="${REPO_DIR}/skills/${NAME}"
    if [[ -e "$TARGET_DIR" ]]; then
      echo "Custom skill '${TARGET_DIR}' already exists." >&2
      exit 1
    fi
    mkdir -p "$TARGET_DIR"
    cat > "${TARGET_DIR}/SKILL.md" <<EOF
---
name: ${NAME}
description: ${DESC}
---

# ${NAME}

Add instructions, workflows, and examples for this skill here.
EOF
    echo "Scaffolded custom skill at ${TARGET_DIR}/SKILL.md"
    "${REPO_DIR}/install.sh" --skip-deps --skip-external
    ;;

  add-dep)
    NAME="${1:-}"
    if [[ -z "$NAME" ]]; then
      echo "Usage: ./skills-ctl.sh add-dep <name> [--check <bin>] [--brew <pkg>] [--npm <pkg>] [--install \"<cmd>\"] [--upgrade \"<cmd>\"] [--uninstall \"<cmd>\"] [--for \"skill1,skill2\"]" >&2
      exit 2
    fi
    shift
    ARGS=(--name "$NAME")
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --check) ARGS+=(--check-cmd "${2:-}"); shift 2 ;;
        --brew) ARGS+=(--brew "${2:-}"); shift 2 ;;
        --pacman) ARGS+=(--pacman "${2:-}"); shift 2 ;;
        --npm) ARGS+=(--npm "${2:-}"); shift 2 ;;
        --install) ARGS+=(--install-cmd "${2:-}"); shift 2 ;;
        --upgrade) ARGS+=(--upgrade-cmd "${2:-}"); shift 2 ;;
        --uninstall) ARGS+=(--uninstall-cmd "${2:-}"); shift 2 ;;
        --for) ARGS+=(--required-by "${2:-}"); shift 2 ;;
        --description) ARGS+=(--description "${2:-}"); shift 2 ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
      esac
    done
    python3 "${REPO_DIR}/scripts/manage-deps.py" --repo-root "$REPO_DIR" add "${ARGS[@]}"
    python3 "${REPO_DIR}/scripts/manage-deps.py" --repo-root "$REPO_DIR" sync-delta
    ;;

  remove-dep)
    NAME="${1:-}"
    if [[ -z "$NAME" ]]; then
      echo "Usage: ./skills-ctl.sh remove-dep <name>" >&2
      exit 2
    fi
    python3 "${REPO_DIR}/scripts/manage-deps.py" --repo-root "$REPO_DIR" remove --name "$NAME"
    python3 "${REPO_DIR}/scripts/manage-deps.py" --repo-root "$REPO_DIR" sync-delta
    ;;

  update)
    "${REPO_DIR}/sync-skills.sh" --verbose
    ;;

  upgrade-all)
    "${REPO_DIR}/weekly-update.sh" --verbose
    ;;

  diagram)
    python3 "${REPO_DIR}/visualizer/server.py" "$@"
    ;;

  *)
    echo "Unknown command: $CMD" >&2
    usage >&2
    exit 2
    ;;
esac
