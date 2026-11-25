# skills-repo

My setup for keeping agent skills, subagents, OpenCode/OpenUsage configs, and their CLI tools in sync across macOS and Linux (including Arch / Pond OS with Fish).

Instead of copying third-party skills into git and letting them go stale, this repo splits things cleanly:

- **Custom and local skills** live in `skills/` and stay versioned here.
- **External skills** live in `skills.json` and get cloned into a git-ignored `.external-skills/` folder straight from their upstream repos.
- **OpenCode & OpenUsage configs** live in `configs/{opencode,openusage}/` and symlink into `~/.config/` with automatic `.bak` backups and secret scanning on import.
- **CLI dependencies** (`opencode`, `agy`, `openusage`, `firecrawl-cli`, `lim`, `gemini-api`) are listed in `skills.json`, checked before installing, synced only when the list changes, and upgraded once a week.

## Getting Started

```bash
# Check/install missing CLI deps, pull external skills, link skills & configs globally
./install.sh

# Turn on the 5-hour delta sync and the weekly full update (crontab or Linux systemd user timers)
./setup-autosync.sh --install
```

### Where skills and configs get linked

| Path | Used by |
| :--- | :--- |
| `~/.agents/skills/` | Universal store (`npx skills`, Codex, Cursor, OpenCode, etc.) |
| `~/.config/opencode/skills/`, `agents/`, & `opencode.json` | [OpenCode V2](https://opencode.ai/docs/skills/) |
| `~/.config/openusage/settings.json` & `themes/` | [OpenUsage](https://github.com/janekbaraniewski/openusage) |
| `~/.gemini/config/skills/` & `agents/` | [Google Antigravity](https://antigravity.google/docs/customization-discovery/) (App + `agy` CLI) |
| `~/.claude/skills/` | Claude Code (linked automatically if `~/.claude` exists, or pass `--include-claude`) |

If you remove a skill or config from the repo, running `./install.sh` cleans up only the symlinks pointing back here. Existing non-symlink config files are backed up as `<file>.bak.<timestamp>` before linking.

## Day-to-Day Commands (`skills-ctl.sh`)

```bash
# List custom skills, upstream skills, dependencies, and tracked configs
./skills-ctl.sh list
./skills-ctl.sh deps
./skills-ctl.sh configs

# Import your current OpenCode / OpenUsage configs into configs/ (scans for accidental API keys)
./skills-ctl.sh import-config all
./skills-ctl.sh import-config opencode
./skills-ctl.sh import-config openusage

# Add an upstream git skill, skill collection, or CLI-installed skill
./skills-ctl.sh add my-skill https://github.com/org/repo.git --subpath skills/my-skill
./skills-ctl.sh add my-pack https://github.com/org/repo.git --subpath skills --collection
./skills-ctl.sh add-cmd rex --check rex --cmd "rex skill setup"

# Remove an external skill (or pass --custom to delete one from skills/)
./skills-ctl.sh remove my-skill
./skills-ctl.sh remove my-custom-skill --custom

# Scaffold a new custom skill under skills/<name>/SKILL.md and link it right away
./skills-ctl.sh new my-workflow --description "What this skill does"

# Add or remove a CLI dependency (supports --brew, --pacman, --npm, --install)
./skills-ctl.sh add-dep my-tool --check mytool --brew mytool --pacman mytool --for "my-skill"
./skills-ctl.sh remove-dep my-tool

# Run the 5-hour delta sync or the weekly full upgrade on demand
./skills-ctl.sh update
./skills-ctl.sh upgrade-all
```

## Two-Tier Low-Power Auto-Sync

No background daemon sits around burning battery. `setup-autosync.sh` uses `crontab` by default, automatically falls back to Linux `systemd --user` timers (`Nice=19`, `IOSchedulingClass=idle`, `Persistent=true`) on Arch / Pond OS when `crontab` isn't installed, and also supports macOS LaunchAgents (`--launchd`).

1. **Every 5 hours (`sync-skills.sh`)**
   - Pulls this repo with `git pull --ff-only`, skipping quietly if you have uncommitted local changes.
   - Checks `skills.json` against `~/.local/state/skills-hub/deps-state.json` for **added or removed dependencies only** (never re-verifies unchanged installs).
   - Fetches upstream skill repos (`git fetch --depth 1`) and only re-links global folders if something changed.
   - Makes sure the weekly update schedule is registered.
2. **Once a week (`weekly-update.sh`, Sundays at 03:00)**
   - Upgrades installed dependencies in `skills.json` (detecting whether a tool was installed via Homebrew before running `brew upgrade`, falling back to `npm`, `pacman`, or the tool's own updater).
   - Runs a full `sync-skills.sh --force` to refresh the repo, all upstream skills, CLI skill setups (like `rex skill setup`), and global links.

```bash
./setup-autosync.sh --install             # Auto-pick crontab (or systemd --user on Linux)
./setup-autosync.sh --install --systemd   # Linux systemd user timers
./setup-autosync.sh --install --launchd   # macOS LaunchAgents
./setup-autosync.sh --status              # Check schedules and recent logs
./setup-autosync.sh --uninstall           # Remove both schedules
```

Logs stay trimmed to 200 lines in `~/.local/state/skills-hub/sync.log` and `~/.local/state/skills-hub/weekly-update.log`.

## What's Inside

### Custom & Local Skills (`skills/`)
- **`orchestrator`** (`@orchestrator` / `/orchestrator`): Explicit-invoke multi-agent orchestration across GPT-6.2 Sol, GPT-6.2 Astra, Claude Sonnet 5.5, and Gemini 4 Hydrogen. Runs head/worker agents in visible Rex panes via OpenCode and Antigravity (`agy`), and launches the **Progress Update Server** in its own Rex pane with automatic OS dark/light theme sync, rendered Markdown message boards, verbose CLI logs, private [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve) HTTPS, and [`rex forward`](https://www.superlogical.com/rex/docs/reference/cli) port forwarding support.
- **`bounce-orchestration`** (`@bounce-orchestration` / `/bounce-orchestration`): Explicit-invoke overnight bounce loop alternating bounded waves between Antigravity (`agy`) and OpenCode (`opencode run`) in Rex panes until a confirmed `cutoff`. Includes an outer **`watchdog.py`** auto-recovery runner that restarts `run.py` if it drops out prematurely before cutoff (visible live in the dashboard's Auto-Recovery view), periodic cross-provider review waves, a `HALF_OPEN` circuit breaker, and a local git backup branch.
- **`gemini-api`**: Optional wrapper for Google's [`gemini-api` CLI](https://github.com/google-gemini/gemini-api-cli) for generating images/audio/music/video, analyzing PDFs/media, transcribing recordings, or running background Deep Research agents.
- **`amphetamine`**: Controls macOS `amphetamine` CLI keep-awake sessions.
- **`yab-browser`**: Drives the Yab browser on macOS via its CLI/MCP tools.

### Upstream Skills (`skills.json`)
- **Git repos:** `find-skills` ([vercel-labs/skills](https://github.com/vercel-labs/skills)), `gemini-frontend-design` ([google-gemini/demolab](https://github.com/google-gemini/demolab)), `draw-icons` ([ronykax/skills](https://github.com/ronykax/skills)), `humanizer` ([blader/humanizer](https://github.com/blader/humanizer)), `codehygiene` ([brianbell-x/codehygiene](https://github.com/brianbell-x/codehygiene)), `write-swift` ([emilkowalski/skills](https://github.com/emilkowalski/skills)), `limrun-xcode` ([limrun-inc/skills](https://github.com/limrun-inc/skills)), `firecrawl-cli` ([firecrawl/cli](https://github.com/firecrawl/cli)), and `firecrawl-workflows` ([firecrawl/skills](https://github.com/firecrawl/skills)).
- **CLI setup:** `rex` (`rex skill setup`). Warns cleanly and continues if `rex` isn't installed.

### Tracked Dependencies (`skills.json`)
- `opencode` ([OpenCode V2](https://github.com/anomalyco/opencode))
- `antigravity` / `agy` ([Google Antigravity CLI](https://antigravity.google/docs/install/))
- `openusage` ([OpenUsage CLI](https://github.com/janekbaraniewski/openusage))
- `firecrawl-cli` ([Firecrawl CLI](https://www.npmjs.com/package/firecrawl-cli))
- `limrun-cli` (`lim`)
- `gemini-api` ([Gemini API CLI](https://github.com/google-gemini/gemini-api-cli))

## Checking OpenCode Model IDs

```bash
./install.sh --check-models
```
