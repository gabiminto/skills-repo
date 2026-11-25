# skills-repo

My setup for keeping agent skills, subagents, and their CLI tools in sync across macOS and Linux.

Instead of copying third-party skills into git and letting them go stale, this repo splits things in two:

- **My own skills** live in `skills/` and stay versioned here.
- **External skills** live in `skills.json` and get cloned into a git-ignored `.external-skills/` folder straight from their upstream repos.
- **CLI dependencies** (`opencode`, `agy`, `openusage`, `firecrawl-cli`, `lim`) are listed in `skills.json`, checked before installing, synced only when the list changes, and upgraded once a week.

## Getting Started

```bash
# Check/install missing CLI deps, pull external skills, and symlink everything globally
./install.sh

# Turn on the 5-hour delta sync and the weekly full update (crontab by default)
./setup-autosync.sh --install
```

### Where skills get linked

`install.sh` symlinks every skill (custom + external) into the global folders that different coding agents read:

| Path | Used by |
| :--- | :--- |
| `~/.agents/skills/` | Universal store (`npx skills`, Codex, Cursor, OpenCode, etc.) |
| `~/.config/opencode/skills/` & `agents/` | [OpenCode V2](https://opencode.ai/docs/skills/) |
| `~/.gemini/config/skills/` & `agents/` | [Google Antigravity](https://antigravity.google/docs/customization-discovery/) (App + `agy` CLI) |
| `~/.claude/skills/` | Claude Code (linked automatically if `~/.claude` exists, or pass `--include-claude`) |

If you remove a skill from `skills.json` or `skills/`, running `install.sh` cleans up only the symlinks that point back to this repo. Anything else you installed manually stays untouched.

## Day-to-Day Commands (`skills-ctl.sh`)

```bash
# See all custom skills, upstream skills, and dependency status
./skills-ctl.sh list
./skills-ctl.sh deps

# Add a single upstream skill or a whole folder of skills from a git repo
./skills-ctl.sh add my-skill https://github.com/org/repo.git --subpath skills/my-skill
./skills-ctl.sh add my-pack https://github.com/org/repo.git --subpath skills --collection

# Add a CLI-installed skill (warns and continues if the binary isn't installed)
./skills-ctl.sh add-cmd rex --check rex --cmd "rex skill setup"

# Remove an external skill (or pass --custom to delete one from skills/)
./skills-ctl.sh remove my-skill
./skills-ctl.sh remove my-custom-skill --custom

# Start a new custom skill under skills/<name>/SKILL.md and link it right away
./skills-ctl.sh new my-workflow --description "What this skill does"

# Add or remove a CLI dependency
./skills-ctl.sh add-dep my-tool --check mytool --brew mytool --for "my-skill"
./skills-ctl.sh remove-dep my-tool

# Run the 5-hour sync or the weekly full upgrade on demand
./skills-ctl.sh update
./skills-ctl.sh upgrade-all
```

## How the Two-Tier Auto-Sync Works

No background daemon sits around burning battery. `setup-autosync.sh` registers two standard `crontab` entries (or macOS LaunchAgents with `ProcessType: Background` and `LowPriorityIO` if you pass `--launchd`), and both scripts run under `nice -n 19` (plus `ionice -c 3` on Linux).

1. **Every 5 hours (`sync-skills.sh`)**
   - Pulls this repo with `git pull --ff-only`, skipping quietly if you have uncommitted local changes.
   - Checks `skills.json` against `~/.local/state/skills-hub/deps-state.json` for **added or removed dependencies only**. Already-tracked tools are never re-verified every 5 hours.
   - Fetches upstream skill repos (`git fetch --depth 1`) and only re-links global folders if something actually changed.
   - Makes sure the weekly update schedule is registered.
2. **Once a week (`weekly-update.sh`, Sundays at 03:00)**
   - Upgrades installed dependencies in `skills.json` (checking whether a tool was installed via Homebrew before running `brew upgrade`, falling back to `npm` or the tool's own updater).
   - Runs a full `sync-skills.sh --force` to refresh the repo, all upstream skills, CLI skill setups (like `rex skill setup`), and global links.

```bash
./setup-autosync.sh --install             # Set up 5-hour + weekly crontab jobs
./setup-autosync.sh --install --launchd   # macOS LaunchAgent alternative
./setup-autosync.sh --status              # Check schedules and recent log lines
./setup-autosync.sh --uninstall           # Remove both schedules
```

Logs stay trimmed to the last 200 lines in `~/.local/state/skills-hub/sync.log` and `~/.local/state/skills-hub/weekly-update.log`.

## What's Inside

### Custom & Local Skills (`skills/`)
- **`orchestrator`** (`@orchestrator` / `/orchestrator`): Explicit-invoke multi-agent orchestration across GPT-6.2 Sol, GPT-6.2 Astra, Claude Sonnet 5.5, and Gemini 4 Hydrogen. Checks live quotas via `agy -p /usage` and [OpenUsage](https://github.com/janekbaraniewski/openusage), opens labeled Rex panes for each worker, and starts a local Progress Update Server (default port `8765`, exposed privately over [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve) HTTPS when Tailscale is connected) with live CLI telemetry logs.
- **`bounce-orchestration`** (`@bounce-orchestration` / `/bounce-orchestration`): Explicit-invoke overnight bounce loop that alternates bounded waves between Antigravity (`agy`) and OpenCode (`opencode run`) until a confirmed end time (`cutoff`). Includes live cutoff controls in the progress dashboard, periodic cross-provider review waves, a `HALF_OPEN` circuit breaker, and a local git backup branch.
- **`amphetamine`**: Controls macOS `amphetamine` CLI keep-awake sessions.
- **`yab-browser`**: Drives the Yab browser on macOS via its CLI/MCP tools.

### Upstream Skills (`skills.json`)
- **Git repos:** `find-skills` ([vercel-labs/skills](https://github.com/vercel-labs/skills)), `frontend-design` ([anthropics/skills](https://github.com/anthropics/skills)), `humanizer` ([blader/humanizer](https://github.com/blader/humanizer)), `codehygiene` ([brianbell-x/codehygiene](https://github.com/brianbell-x/codehygiene)), `write-swift` ([emilkowalski/skills](https://github.com/emilkowalski/skills)), `limrun-xcode` ([limrun-inc/skills](https://github.com/limrun-inc/skills)), `firecrawl-cli` ([firecrawl/cli](https://github.com/firecrawl/cli)), and `firecrawl-workflows` ([firecrawl/skills](https://github.com/firecrawl/skills)).
- **CLI setup:** `rex` (`rex skill setup`). If `rex` isn't installed on the machine, `install.sh` prints a note and moves on.

### Tracked Dependencies (`skills.json`)
- `opencode` ([OpenCode V2](https://github.com/anomalyco/opencode))
- `antigravity` / `agy` ([Google Antigravity CLI](https://antigravity.google/docs/install/))
- `openusage` ([OpenUsage CLI](https://github.com/janekbaraniewski/openusage))
- `firecrawl-cli` ([Firecrawl CLI](https://www.npmjs.com/package/firecrawl-cli))
- `limrun-cli` (`lim`)

When you drop a dependency from `skills.json`, it is only uninstalled automatically if this repo originally installed it. Pre-existing tools on your machine are left alone.

## Layout

```text
.
├── install.sh                   # Checks deps, pulls upstream skills, links global folders
├── skills-ctl.sh                # Add, remove, scaffold, list, and update skills or deps
├── sync-skills.sh               # 5-hour low-power delta sync
├── weekly-update.sh             # Weekly full dependency + skill upgrade
├── setup-autosync.sh            # Crontab / macOS LaunchAgent installer
├── skills.json                  # Upstream skills + CLI dependency manifest
├── scripts/
│   ├── manage-deps.py           # Dependency checker, delta sync, and weekly upgrader
│   └── sync-external.py         # Shallow git fetcher and CLI skill runner
├── agents/                      # OpenCode subagents (orch-*.md)
├── agents-antigravity/          # Antigravity subagents (orch-*.md)
└── skills/                      # Custom & local skills committed to git
    ├── orchestrator/
    ├── bounce-orchestration/
    ├── amphetamine/
    └── yab-browser/
```

## Checking OpenCode Model IDs

Provider prefixes in OpenCode depend on how you logged in (`openai/...`, `anthropic/...`, `opencode/...`, etc.). To verify the IDs in `agents/orch-*.md`:

```bash
./install.sh --check-models
```
