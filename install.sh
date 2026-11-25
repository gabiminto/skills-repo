#!/usr/bin/env bash
set -euo pipefail

# Install or uninstall the OpenCode Orchestrator skill and custom subagents globally.
# Usage:
#   ./install.sh                # Symlink into ~/.config/opencode/ (recommended for git workflow)
#   ./install.sh --copy         # Copy files instead of symlinking
#   ./install.sh --uninstall    # Remove installed skill and orch-* agents
#   ./install.sh --check-models # List available OpenCode models to verify agent model IDs

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPENCODE_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/opencode"
SKILLS_DEST="${OPENCODE_DIR}/skills/orchestrator"
AGENTS_DEST="${OPENCODE_DIR}/agents"

MODE="symlink"
ACTION="install"

for arg in "$@"; do
  case "$arg" in
    --copy) MODE="copy" ;;
    --symlink) MODE="symlink" ;;
    --uninstall) ACTION="uninstall" ;;
    --check-models) ACTION="check-models" ;;
    -h|--help)
      sed -n '3,9p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown option: $arg" >&2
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

if [[ "$ACTION" == "uninstall" ]]; then
  rm -rf "$SKILLS_DEST"
  for agent_file in "${REPO_DIR}"/agents/orch-*.md; do
    base="$(basename "$agent_file")"
    rm -f "${AGENTS_DEST}/${base}"
  done
  echo "Uninstalled orchestrator skill and orch-* subagents from ${OPENCODE_DIR}."
  exit 0
fi

mkdir -p "${OPENCODE_DIR}/skills" "${AGENTS_DEST}"
chmod +x "${REPO_DIR}"/skills/orchestrator/scripts/*.sh

rm -rf "$SKILLS_DEST"
if [[ "$MODE" == "symlink" ]]; then
  ln -s "${REPO_DIR}/skills/orchestrator" "$SKILLS_DEST"
else
  cp -R "${REPO_DIR}/skills/orchestrator" "$SKILLS_DEST"
fi

for agent_file in "${REPO_DIR}"/agents/orch-*.md; do
  base="$(basename "$agent_file")"
  rm -f "${AGENTS_DEST}/${base}"
  if [[ "$MODE" == "symlink" ]]; then
    ln -s "$agent_file" "${AGENTS_DEST}/${base}"
  else
    cp "$agent_file" "${AGENTS_DEST}/${base}"
  fi
done

echo "Installed orchestrator skill (${MODE}) -> ${SKILLS_DEST}"
echo "Installed subagents (${MODE}) -> ${AGENTS_DEST}/orch-*.md"
echo ""
echo "Next steps:"
echo "  1. Run './install.sh --check-models' to verify your exact provider/model IDs in agents/orch-*.md."
echo "  2. Restart OpenCode, then invoke explicitly with '@orchestrator <your goal>'."
