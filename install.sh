#!/usr/bin/env bash
set -euo pipefail

# Install or uninstall all skills (orchestrator, bounce-orchestration) and
# custom subagents globally for OpenCode (~/.config/opencode/) and/or
# Antigravity (~/.gemini/config/).
#
# Usage:
#   ./install.sh                          # Symlink into both OpenCode and Antigravity (default)
#   ./install.sh --target opencode        # OpenCode only
#   ./install.sh --target antigravity     # Antigravity (App + agy CLI) only
#   ./install.sh --copy                   # Copy files instead of symlinking
#   ./install.sh --uninstall              # Uninstall from selected target(s)
#   ./install.sh --check-models           # List available OpenCode models to verify agent model IDs

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPENCODE_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/opencode"
ANTIGRAVITY_DIR="${HOME}/.gemini/config"

MODE="symlink"
ACTION="install"
TARGET="all"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --copy) MODE="copy"; shift ;;
    --symlink) MODE="symlink"; shift ;;
    --uninstall) ACTION="uninstall"; shift ;;
    --check-models) ACTION="check-models"; shift ;;
    --target)
      TARGET="${2:-}"
      if [[ "$TARGET" != "all" && "$TARGET" != "opencode" && "$TARGET" != "antigravity" ]]; then
        echo "Invalid --target '$TARGET'. Expected: all, opencode, or antigravity." >&2
        exit 2
      fi
      shift 2
      ;;
    -h|--help)
      sed -n '3,14p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 2
      ;;
  esac
done

if [[ "$ACTION" == "check-models" ]]; then
  export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
  if ! command -v opencode >/dev/null 2>&1; then
    echo "opencode CLI not found on PATH." >&2
    exit 1
  fi
  echo "Available OpenCode models (update model: in agents/orch-*.md if your provider prefix differs):"
  opencode models
  exit 0
fi

install_pair() {
  local src="$1"
  local dst="$2"
  rm -rf "$dst"
  if [[ "$MODE" == "symlink" ]]; then
    ln -s "$src" "$dst"
  else
    cp -R "$src" "$dst"
  fi
}

if [[ "$ACTION" == "uninstall" ]]; then
  if [[ "$TARGET" == "all" || "$TARGET" == "opencode" ]]; then
    for skill_dir in "${REPO_DIR}"/skills/*/; do
      skill_name="$(basename "$skill_dir")"
      rm -rf "${OPENCODE_DIR}/skills/${skill_name}"
    done
    for agent_file in "${REPO_DIR}"/agents/orch-*.md; do
      rm -f "${OPENCODE_DIR}/agents/$(basename "$agent_file")"
    done
    echo "Uninstalled skills and orch-* agents from OpenCode (${OPENCODE_DIR})."
  fi
  if [[ "$TARGET" == "all" || "$TARGET" == "antigravity" ]]; then
    for skill_dir in "${REPO_DIR}"/skills/*/; do
      skill_name="$(basename "$skill_dir")"
      rm -rf "${ANTIGRAVITY_DIR}/skills/${skill_name}"
    done
    for agent_file in "${REPO_DIR}"/agents-antigravity/orch-*.md; do
      rm -f "${ANTIGRAVITY_DIR}/agents/$(basename "$agent_file")"
    done
    echo "Uninstalled skills and orch-* agents from Antigravity (${ANTIGRAVITY_DIR})."
  fi
  exit 0
fi

for script_file in "${REPO_DIR}"/skills/*/scripts/*.sh; do
  [[ -f "$script_file" ]] && chmod +x "$script_file"
done

if [[ "$TARGET" == "all" || "$TARGET" == "opencode" ]]; then
  mkdir -p "${OPENCODE_DIR}/skills" "${OPENCODE_DIR}/agents"
  for skill_dir in "${REPO_DIR}"/skills/*/; do
    skill_name="$(basename "$skill_dir")"
    install_pair "${skill_dir%/}" "${OPENCODE_DIR}/skills/${skill_name}"
  done
  for agent_file in "${REPO_DIR}"/agents/orch-*.md; do
    install_pair "$agent_file" "${OPENCODE_DIR}/agents/$(basename "$agent_file")"
  done
  echo "Installed OpenCode (${MODE}) -> ${OPENCODE_DIR}/skills/{orchestrator,bounce-orchestration} + agents/orch-*.md"
fi

if [[ "$TARGET" == "all" || "$TARGET" == "antigravity" ]]; then
  mkdir -p "${ANTIGRAVITY_DIR}/skills" "${ANTIGRAVITY_DIR}/agents"
  for skill_dir in "${REPO_DIR}"/skills/*/; do
    skill_name="$(basename "$skill_dir")"
    install_pair "${skill_dir%/}" "${ANTIGRAVITY_DIR}/skills/${skill_name}"
  done
  for agent_file in "${REPO_DIR}"/agents-antigravity/orch-*.md; do
    install_pair "$agent_file" "${ANTIGRAVITY_DIR}/agents/$(basename "$agent_file")"
  done
  echo "Installed Antigravity (${MODE}) -> ${ANTIGRAVITY_DIR}/skills/{orchestrator,bounce-orchestration} + agents/orch-*.md"
fi

echo ""
echo "Next steps:"
echo "  1. Run './install.sh --check-models' to verify your exact OpenCode provider/model IDs in agents/orch-*.md."
echo "  2. In OpenCode, invoke explicitly with '@orchestrator' or '@bounce-orchestration'."
echo "  3. In Antigravity (App or agy CLI), invoke explicitly with '/orchestrator' or '/bounce-orchestration'."
