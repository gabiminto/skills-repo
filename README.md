# Global Agent Skills Hub (macOS + Linux)

A cross-platform global skills repository, dependency manager, and low-power sync toolkit for **OpenCode V2**, **Google Antigravity** (App + `agy` CLI), **Codex**, **Cursor**, **Claude Code**, and any agent reading `~/.agents/skills/`.

- **Custom / local skills** live in `skills/` and are committed to this repository.
- **Third-party upstream skills** are declared in `skills.json` and fetched into a git-ignored local cache (`.external-skills/`) so upstream repos stay out of your git history.
- **Skill dependencies** (`opencode`, `agy`, `openusage`, `firecrawl-cli`, `lim`) are declared in `skills.json`, checked before installing, delta-synced on changes, and upgraded weekly.
- **CLI-installed skills** (such as `rex` via `rex skill setup`) are triggered automatically during install, with a clean warning if the CLI isn't installed on a machine.
- **Low-power auto-sync** (`setup-autosync.sh`) schedules both a **5-hour delta sync** (`sync-skills.sh`) and a **weekly full update** (`weekly-update.sh`) with zero resident daemon.

## Quick Start

```bash
# 1. Check/install missing dependencies + fetch upstream skills + symlink into all global agent directories
./install.sh

# 2. Enable 5-hour delta sync + weekly full update (macOS + Linux crontab)
./setup-autosync.sh --install
```

### Global Directories Linked

| Target | Path | Agents |
| :--- | :--- | :--- |
| Universal | `~/.agents/skills/` | `npx skills`, Codex, Cursor, OpenCode, compatible agents |
| OpenCode | `~/.config/opencode/skills/` + `agents/` | [OpenCode V2](https://opencode.ai/docs/skills/) |
| Antigravity | `~/.gemini/config/skills/` + `agents/` | [Google Antigravity](https://antigravity.google/docs/customization-discovery/) (App + `agy` CLI) |
| Claude Code | `~/.claude/skills/` | Auto-linked if `~/.claude` exists (or pass `--include-claude`) |

Removing a skill from `skills.json` or `skills/` automatically prunes its stale symlinks from those directories without touching unrelated user skills.

## Managing Skills & Dependencies (`skills-ctl.sh`)

```bash
# List custom skills, external upstream skills, and dependency status
./skills-ctl.sh list
./skills-ctl.sh deps

# Add a single upstream skill or multi-skill collection
./skills-ctl.sh add my-skill https://github.com/org/repo.git --subpath skills/my-skill
./skills-ctl.sh add my-pack https://github.com/org/repo.git --subpath skills --collection

# Add a CLI-installed skill (warns cleanly if binary is absent)
./skills-ctl.sh add-cmd rex --check rex --cmd "rex skill setup"

# Remove an external skill (or pass --custom to remove a custom skill in skills/)
./skills-ctl.sh remove my-skill
./skills-ctl.sh remove my-custom-skill --custom

# Scaffold a new custom skill under skills/<name>/SKILL.md and link it globally
./skills-ctl.sh new my-workflow --description "Short trigger description"

# Add or remove a tracked CLI dependency
./skills-ctl.sh add-dep my-tool --check mytool --brew mytool --for "my-skill"
./skills-ctl.sh remove-dep my-tool

# Run 5-hour delta sync or weekly full upgrade immediately
./skills-ctl.sh update
./skills-ctl.sh upgrade-all
```

## Dependencies & Two-Tier Low-Power Sync

### Tracked Dependencies (`skills.json -> dependencies`)
- **`opencode`** ([OpenCode V2](https://github.com/anomalyco/opencode)) — required by `orchestrator`, `bounce-orchestration`
- **`antigravity` (`agy`)** ([Google Antigravity CLI](https://antigravity.google/docs/install/)) — required by `orchestrator`, `bounce-orchestration`
- **`openusage`** ([OpenUsage CLI](https://github.com/janekbaraniewski/openusage)) — required by `orchestrator`, `bounce-orchestration`
- **`firecrawl-cli` (`firecrawl`)** ([Firecrawl CLI](https://github.com/firecrawl/cli)) — required by `firecrawl-cli`, `firecrawl-workflows`
- **`limrun-cli` (`lim`)** — required by `limrun-xcode`

`install.sh` checks `command -v` / `which` for each dependency **before** installing so already-installed tools are skipped. Local tracking state lives in `~/.local/state/skills-hub/deps-state.json`. If you remove a dependency from `skills.json`, it is only uninstalled automatically if it was originally installed by this hub (pre-existing system tools are left untouched).

### 1. Every 5 Hours (`sync-skills.sh` — Ultra-Low-Power Delta Sync)
- Runs under `nice -n 19` (and `ionice -c 3` on Linux) with an atomic lockfile.
- Auto-registers the weekly update job if it isn't already scheduled.
- Pulls this hub repo (`git pull --ff-only`, skipping safely if your working tree has local edits).
- **Delta-only dependency check:** compares `skills.json` against `deps-state.json` and **only** installs newly added dependencies or removes dropped ones — it never re-verifies unchanged dependencies every 5 hours.
- Refreshes upstream external skills (`git fetch --depth 1`) and re-links globals only if something changed.

### 2. Weekly Full Update (`weekly-update.sh` — Sundays 03:00)
- Upgrades all currently installed tracked dependencies (`brew upgrade` / `npm install -g ...@latest` / official CLI updaters).
- Runs a full `sync-skills.sh --force` to update the hub repo, all upstream external skills, CLI skill setups (like `rex skill setup`), and global symlinks.

```bash
./setup-autosync.sh --install             # 5-hour + weekly crontab jobs (macOS & Linux)
./setup-autosync.sh --install --launchd   # Optional macOS LaunchAgents (Background + LowPriorityIO)
./setup-autosync.sh --status              # Check both schedules + recent logs
./setup-autosync.sh --uninstall           # Remove both schedules
```

Logs are capped at 200 lines in `~/.local/state/skills-hub/sync.log` and `~/.local/state/skills-hub/weekly-update.log`.

## Included Custom & Local Skills (`skills/`)

1. **`orchestrator`** (`@orchestrator` / `/orchestrator`) — Explicit-invoke interactive multi-agent orchestration with live `agy` + `openusage` quota routing, visible **Rex panes**, and the **Progress Update Server** telemetry dashboard (default port `8765`, with automatic private [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve) HTTPS).
2. **`bounce-orchestration`** (`@bounce-orchestration` / `/bounce-orchestration`) — Explicit-invoke unattended bounce loop with explicit end-time (`cutoff`), live cutoff editor in the Progress Update Server, `HALF_OPEN` circuit breaker, periodic cross-provider review waves, and git safety backup ref.
3. **`amphetamine`** — Local macOS `amphetamine` CLI keep-awake skill.
4. **`yab-browser`** — Local Yab Mac browser automation skill.

## Tracked Upstream Skills (`skills.json -> external_skills`)

- **Git upstreams:** `find-skills` (`vercel-labs/skills`), `frontend-design` (`anthropics/skills`), `humanizer` (`blader/humanizer`), `codehygiene` (`brianbell-x/codehygiene`), `write-swift` (`emilkowalski/skills`), `limrun-xcode` (`limrun-inc/skills`), `firecrawl-cli` (`firecrawl/cli`), and `firecrawl-workflows` (`firecrawl/skills`).
- **CLI-installed:** `rex` (runs `rex skill setup`; if `rex` is not installed, prints a warning and continues).

## Repository Layout

```text
.
├── install.sh                   # Universal cross-platform installer (deps + skills + global links)
├── skills-ctl.sh                # Add, remove, scaffold, list, and update skills & dependencies
├── sync-skills.sh               # Low-power 5-hour delta sync (auto-ensures weekly update)
├── weekly-update.sh             # Weekly full upgrade of dependencies + skills
├── setup-autosync.sh            # Cross-platform crontab / LaunchAgent scheduler
├── skills.json                  # Declarative manifest of dependencies + upstream skills
├── scripts/
│   ├── manage-deps.py           # Cross-platform dependency checker, delta-syncer & upgrader
│   └── sync-external.py         # Zero-dependency upstream git & CLI skill fetcher
├── agents/                      # OpenCode V2 subagents (orch-*.md)
├── agents-antigravity/          # Antigravity subagents (orch-*.md)
└── skills/                      # Committed custom & local-only skills
    ├── orchestrator/
    ├── bounce-orchestration/
    ├── amphetamine/
    └── yab-browser/
```

## Verify OpenCode Model IDs

```bash
./install.sh --check-models
```
