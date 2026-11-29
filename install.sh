#!/usr/bin/env bash
set -euo pipefail

# Universal cross-platform Global Skills Hub installer (macOS + Linux).
# Compatible with macOS Bash 3.2+ and Linux Bash 4/5+.
#
# Usage:
#   ./install.sh                          # Check deps + sync external skills + link all targets (default)
#   ./install.sh --target opencode        # Only OpenCode (all|agents|opencode|antigravity|claude)
#   ./install.sh --include-claude         # Also create/link ~/.claude/skills even if ~/.claude doesn't exist
#   ./install.sh --skip-deps              # Skip dependency checks/installs
#   ./install.sh --skip-external          # Link custom + already-cached external skills without fetching
#   ./install.sh --offline-ok             # Do not fail if upstream git fetch cannot reach network
#   ./install.sh --copy                   # Copy directories instead of symlinking
#   ./install.sh --uninstall              # Remove hub-managed symlinks from selected target(s)
#   ./install.sh --check-models           # List available OpenCode models to verify agents/orch-*.md
#   ./install.sh --quiet                  # Minimal output (used by background sync)

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$HOME/.opencode/bin:$PATH"

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AGENTS_SKILLS_DIR="${HOME}/.agents/skills"
OPENCODE_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/opencode"
ANTIGRAVITY_DIR="${HOME}/.gemini/config"
CLAUDE_DIR="${HOME}/.claude"

MODE="symlink"
ACTION="install"
TARGET="all"
SKIP_DEPS=0
SKIP_EXTERNAL=0
SKIP_CONFIGS=0
OFFLINE_OK=0
INCLUDE_CLAUDE=0
QUIET=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --copy) MODE="copy"; shift ;;
    --symlink) MODE="symlink"; shift ;;
    --uninstall) ACTION="uninstall"; shift ;;
    --check-models) ACTION="check-models"; shift ;;
    --skip-deps) SKIP_DEPS=1; shift ;;
    --skip-external) SKIP_EXTERNAL=1; shift ;;
    --skip-configs) SKIP_CONFIGS=1; shift ;;
    --offline-ok) OFFLINE_OK=1; shift ;;
    --include-claude) INCLUDE_CLAUDE=1; shift ;;
    --quiet) QUIET=1; shift ;;
    --target)
      TARGET="${2:-}"
      case "$TARGET" in
        all|agents|opencode|antigravity|claude) ;;
        *)
          echo "Invalid --target '$TARGET'. Expected: all, agents, opencode, antigravity, or claude." >&2
          exit 2
          ;;
      esac
      shift 2
      ;;
    -h|--help)
      sed -n '4,18p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 2
      ;;
  esac
done

log() {
  if [[ "$QUIET" -eq 0 ]]; then
    echo "$@"
  fi
}

if [[ "$ACTION" == "check-models" ]]; then
  if ! command -v opencode >/dev/null 2>&1; then
    echo "opencode CLI not found on PATH." >&2
    exit 1
  fi
  echo "Available OpenCode models (update model: in agents/orch-*.md if your provider prefix differs):"
  opencode models
  exit 0
fi

# Collect target skill directories based on --target
SKILL_TARGETS=()
if [[ "$TARGET" == "all" || "$TARGET" == "agents" ]]; then
  SKILL_TARGETS+=("$AGENTS_SKILLS_DIR")
fi
if [[ "$TARGET" == "all" || "$TARGET" == "opencode" ]]; then
  SKILL_TARGETS+=("${OPENCODE_DIR}/skills")
fi
if [[ "$TARGET" == "all" || "$TARGET" == "antigravity" ]]; then
  SKILL_TARGETS+=("${ANTIGRAVITY_DIR}/skills")
fi
if [[ "$TARGET" == "claude" ]] || [[ "$TARGET" == "all" && ( "$INCLUDE_CLAUDE" -eq 1 || -d "$CLAUDE_DIR" ) ]]; then
  SKILL_TARGETS+=("${CLAUDE_DIR}/skills")
fi

# Remove symlinks in a target dir that point inside REPO_DIR (never touches unrelated user skills)
prune_repo_links() {
  local dir="$1"
  local keep_list="${2:-}"
  [[ -d "$dir" ]] || return 0
  local entry name target
  for entry in "$dir"/*; do
    [[ -L "$entry" ]] || continue
    target="$(readlink "$entry" || true)"
    case "$target" in
      "${REPO_DIR}/"*)
        name="$(basename "$entry")"
        if [[ -z "$keep_list" ]] || ! printf '%s\n' "$keep_list" | grep -Fxq "$name"; then
          rm -f "$entry"
        fi
        ;;
    esac
  done
}

install_item() {
  local src="$1"
  local dst="$2"
  if [[ "$MODE" == "symlink" ]]; then
    if [[ -L "$dst" && "$(readlink "$dst")" == "$src" ]]; then
      return 0
    fi
    rm -rf "$dst"
    ln -s "$src" "$dst"
  else
    rm -rf "$dst"
    cp -RL "$src" "$dst"
  fi
}

if [[ "$ACTION" == "uninstall" ]]; then
  if [[ "${#SKILL_TARGETS[@]}" -gt 0 ]]; then
    for dir in "${SKILL_TARGETS[@]}"; do
      prune_repo_links "$dir" ""
      log "Removed hub-managed skill links from ${dir}"
    done
  fi
  if [[ "$TARGET" == "all" || "$TARGET" == "opencode" ]]; then
    prune_repo_links "${OPENCODE_DIR}/agents" ""
    log "Removed hub-managed agents from ${OPENCODE_DIR}/agents"
  fi
  if [[ "$TARGET" == "all" || "$TARGET" == "antigravity" ]]; then
    prune_repo_links "${ANTIGRAVITY_DIR}/agents" ""
    log "Removed hub-managed agents from ${ANTIGRAVITY_DIR}/agents"
  fi
  if [[ "$SKIP_CONFIGS" -eq 0 && -f "${REPO_DIR}/scripts/manage-configs.py" ]] && command -v python3 >/dev/null 2>&1; then
    CFG_UNLINK_ARGS=(--repo-root "$REPO_DIR" unlink)
    [[ "$QUIET" -eq 1 ]] && CFG_UNLINK_ARGS+=(--quiet)
    python3 "${REPO_DIR}/scripts/manage-configs.py" "${CFG_UNLINK_ARGS[@]}"
  fi
  if [[ -f "${REPO_DIR}/scripts/sync-fonts.py" ]] && command -v python3 >/dev/null 2>&1; then
    FONT_UN_ARGS=(--repo-root "$REPO_DIR" uninstall)
    [[ "$QUIET" -eq 1 ]] && FONT_UN_ARGS+=(--quiet)
    python3 "${REPO_DIR}/scripts/sync-fonts.py" "${FONT_UN_ARGS[@]}"
  fi
  exit 0
fi

# 1. Ensure helper scripts are executable
for script_file in \
  "${REPO_DIR}"/skills/*/scripts/*.sh \
  "${REPO_DIR}"/skills/*/scripts/*.py \
  "${REPO_DIR}"/scripts/*.py \
  "${REPO_DIR}"/*.sh; do
  [[ -f "$script_file" ]] && chmod +x "$script_file"
done

# 2. Check & install missing skill dependencies (skips anything already installed)
if [[ "$SKIP_DEPS" -eq 0 && -f "${REPO_DIR}/skills.json" && -f "${REPO_DIR}/scripts/manage-deps.py" ]]; then
  if command -v python3 >/dev/null 2>&1; then
    DEP_ARGS=(--repo-root "$REPO_DIR" ensure)
    [[ "$QUIET" -eq 1 ]] && DEP_ARGS+=(--quiet)
    python3 "${REPO_DIR}/scripts/manage-deps.py" "${DEP_ARGS[@]}"
  else
    echo "[warn] python3 not found; skipping dependency checks." >&2
  fi
fi

# 3. Fetch/update external skills & run CLI installers (e.g. rex skill setup)
if [[ -f "${REPO_DIR}/skills.json" && -f "${REPO_DIR}/scripts/sync-external.py" ]]; then
  SYNC_ARGS=(--repo-root "$REPO_DIR" sync)
  [[ "$SKIP_EXTERNAL" -eq 1 ]] && SYNC_ARGS+=(--skip-fetch)
  [[ "$OFFLINE_OK" -eq 1 ]] && SYNC_ARGS+=(--offline-ok)
  [[ "$QUIET" -eq 1 ]] && SYNC_ARGS+=(--quiet)
  if command -v python3 >/dev/null 2>&1; then
    python3 "${REPO_DIR}/scripts/sync-external.py" "${SYNC_ARGS[@]}"
  else
    echo "[warn] python3 not found; skipping external skills sync from skills.json." >&2
  fi
fi

# 4. Build list of all skills to link (custom skills/ take precedence over .external-skills/resolved/)
SKILL_NAMES=()
SKILL_PATHS=()

if [[ -d "${REPO_DIR}/skills" ]]; then
  for skill_dir in "${REPO_DIR}"/skills/*/; do
    [[ -f "${skill_dir}SKILL.md" ]] || continue
    skill_name="$(basename "$skill_dir")"
    SKILL_NAMES+=("$skill_name")
    SKILL_PATHS+=("${skill_dir%/}")
  done
fi

if [[ -d "${REPO_DIR}/.external-skills/resolved" ]]; then
  for ext_entry in "${REPO_DIR}"/.external-skills/resolved/*; do
    [[ -e "$ext_entry" ]] || continue
    skill_name="$(basename "$ext_entry")"
    if [[ -d "${REPO_DIR}/skills/${skill_name}" ]]; then
      continue
    fi
    SKILL_NAMES+=("$skill_name")
    SKILL_PATHS+=("$ext_entry")
  done
fi

KEEP_NAMES=""
if [[ "${#SKILL_NAMES[@]}" -gt 0 ]]; then
  KEEP_NAMES="$(printf '%s\n' "${SKILL_NAMES[@]}")"
fi

# 5. Link skills into every selected global agent directory & prune removed skills
if [[ "${#SKILL_TARGETS[@]}" -gt 0 ]]; then
  for dir in "${SKILL_TARGETS[@]}"; do
    mkdir -p "$dir"
    prune_repo_links "$dir" "$KEEP_NAMES"
    if [[ "${#SKILL_NAMES[@]}" -gt 0 ]]; then
      idx=0
      while [[ "$idx" -lt "${#SKILL_NAMES[@]}" ]]; do
        install_item "${SKILL_PATHS[$idx]}" "${dir}/${SKILL_NAMES[$idx]}"
        idx=$((idx + 1))
      done
    fi
    log "Linked ${#SKILL_NAMES[@]} skills (${MODE}) -> ${dir}"
  done
fi

# 6. Link OpenCode & Antigravity custom subagents
if [[ "$TARGET" == "all" || "$TARGET" == "opencode" ]]; then
  mkdir -p "${OPENCODE_DIR}/agents"
  OPENCODE_AGENTS=()
  for agent_file in "${REPO_DIR}"/agents/orch-*.md; do
    [[ -f "$agent_file" ]] || continue
    name="$(basename "$agent_file")"
    OPENCODE_AGENTS+=("$name")
    install_item "$agent_file" "${OPENCODE_DIR}/agents/${name}"
  done
  KEEP_OC=""
  if [[ "${#OPENCODE_AGENTS[@]}" -gt 0 ]]; then
    KEEP_OC="$(printf '%s\n' "${OPENCODE_AGENTS[@]}")"
  fi
  prune_repo_links "${OPENCODE_DIR}/agents" "$KEEP_OC"
  log "Linked ${#OPENCODE_AGENTS[@]} OpenCode agents (${MODE}) -> ${OPENCODE_DIR}/agents"
fi

if [[ "$TARGET" == "all" || "$TARGET" == "antigravity" ]]; then
  mkdir -p "${ANTIGRAVITY_DIR}/agents"
  AGY_AGENTS=()
  for agent_file in "${REPO_DIR}"/agents-antigravity/orch-*.md; do
    [[ -f "$agent_file" ]] || continue
    name="$(basename "$agent_file")"
    AGY_AGENTS+=("$name")
    install_item "$agent_file" "${ANTIGRAVITY_DIR}/agents/${name}"
  done
  KEEP_AGY=""
  if [[ "${#AGY_AGENTS[@]}" -gt 0 ]]; then
    KEEP_AGY="$(printf '%s\n' "${AGY_AGENTS[@]}")"
  fi
  prune_repo_links "${ANTIGRAVITY_DIR}/agents" "$KEEP_AGY"
  log "Linked ${#AGY_AGENTS[@]} Antigravity agents (${MODE}) -> ${ANTIGRAVITY_DIR}/agents"
fi

# 7. Link tracked OpenCode & OpenUsage configs (auto-backs up existing local files)
if [[ "$SKIP_CONFIGS" -eq 0 && -f "${REPO_DIR}/scripts/manage-configs.py" ]] && command -v python3 >/dev/null 2>&1; then
  CFG_ARGS=(--repo-root "$REPO_DIR" link)
  [[ "$MODE" == "copy" ]] && CFG_ARGS+=(--copy)
  [[ "$QUIET" -eq 1 ]] && CFG_ARGS+=(--quiet)
  python3 "${REPO_DIR}/scripts/manage-configs.py" "${CFG_ARGS[@]}"
fi

# 8. Install bundled open-source fonts from fonts/ into OS user fonts directory
if [[ -d "${REPO_DIR}/fonts" && -f "${REPO_DIR}/scripts/sync-fonts.py" ]] && command -v python3 >/dev/null 2>&1; then
  FONT_ARGS=(--repo-root "$REPO_DIR" install)
  [[ "$MODE" == "copy" ]] && FONT_ARGS+=(--copy)
  [[ "$QUIET" -eq 1 ]] && FONT_ARGS+=(--quiet)
  python3 "${REPO_DIR}/scripts/sync-fonts.py" "${FONT_ARGS[@]}"
fi

if [[ "$QUIET" -eq 0 ]]; then
  echo ""
  echo "skills-repo installed (${#SKILL_NAMES[@]} skills linked)."
  if [[ "${SHELL:-}" == */fish ]]; then
    echo "Fish shell note: make sure ~/.local/bin and ~/.opencode/bin are in your PATH:"
    echo "  fish_add_path ~/.local/bin ~/.opencode/bin"
  fi
  echo "Manage skills, configs & dependencies anytime with:"
  echo "  ./skills-ctl.sh list"
  echo "  ./skills-ctl.sh deps"
  echo "  ./skills-ctl.sh configs"
  echo "  ./skills-ctl.sh import-config <opencode|openusage|all>"
  echo "  ./skills-ctl.sh add <name> <git-url> [--subpath <path>] [--collection]"
  echo "  ./skills-ctl.sh remove <name>"
  echo "  ./skills-ctl.sh new <name>"
  echo "  ./setup-autosync.sh --install   # 5-hour sync + weekly full update"
fi
