# skills-repo

Cross-platform Global Skills Hub for keeping AI coding agent skills, custom subagents, bundled open-source fonts, OpenCode/OpenUsage configs, and CLI tools in sync across **macOS** and **Linux** (including Arch / Pond OS with Fish).

Instead of copying third-party skills into git and letting them go stale, this repo splits things cleanly:

- **Custom skills** live in `skills/` and stay versioned here.
- **External skills** live in `skills.json` and get cloned into a git-ignored `.external-skills/` folder straight from their upstream repos.
- **Bundled SIL OFL fonts** live in `fonts/` and install automatically into your OS user font directory (`~/Library/Fonts` on macOS, `~/.local/share/fonts` on Linux).
- **OpenCode & OpenUsage configs** live in `configs/{opencode,openusage}/` with secret scanning on import; stateful files like `openusage/settings.json` are copied once per machine so local auto-detected paths never dirty git.
- **CLI dependencies** (`opencode`, `agy`, `codexbar`, `lim`, `gemini-api`) are listed in `skills.json`, checked before installing, synced only when the list changes, and upgraded once a week.

## New Machine Quick Start

Clone this repository on any macOS or Linux machine (Bash, Zsh, or Fish) and run:

```bash
# Check/install missing CLI deps, pull external skills, install fonts, and link skills & configs globally
./install.sh

# Optional: turn on the 5-hour delta sync and weekly full update (crontab, systemd --user, or launchd)
./setup-autosync.sh --install
```

On **Fish**, add `~/.local/bin` and `~/.opencode/bin` to your PATH (`fish_add_path ~/.local/bin ~/.opencode/bin`).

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

### Custom Skills (`skills/`)
- **`orchestrator`**: Multi-agent orchestration across OpenCode and Antigravity (`agy`) with dynamic priority-weighted Rex panes (auto-deprioritizing finished panes, OSC 7501 status reporting, readable NDJSON stream formatting) and a local **Progress Update Server** with OS theme sync, delayed-request read receipts, private Tailscale Serve HTTPS, and `rex forward` port forwarding support.
- **`bounce-orchestration`**: Overnight autonomous bounce loop alternating bounded waves between Antigravity (`agy`) and OpenCode (`opencode run`) in Rex panes until a confirmed `cutoff`, with `watchdog.py` auto-recovery, cross-provider reviews, a `HALF_OPEN` circuit breaker, and a local git backup branch.
- **`frontend-craft`**: Production web design & engineering skill pairing a two-tone dithered editorial aesthetic (100% solid opaque surfaces, corner-anchored Bayer blobs, gradient-masked primary buttons, bundled SIL OFL typography) with `dithercn`, `draw-icons`, `shadcn`, `ui-design-brain`, `web-design-guidelines`, and `fix-layout-shift`.
- **`project-dashboard`**: Self-hosted, zero-dependency live operational dashboards for running projects, background jobs, and distributed workers, pairing a Python stdlib `ThreadingHTTPServer` (hybrid pull/push telemetry, command queue, rolling throughput, parallel ETA) with a single-file `frontend-craft` Operate Mode UI (dual spatial + quantitative progress visuals, 1s client extrapolation, mobile-first ergonomics).
- **`macos-craft`**: Native macOS 27 SwiftUI & AppKit skill pairing full-bleed Paper/Ash sheets, a single unified `.inspector`, bundled typography, and SwiftUI 6 motion with MV + `@Observable` architecture, Sparkle/DMG distribution, and bundled `xctrace` Instruments profiling scripts.
- **`gemini-api`**: Wrapper for Google's `gemini-api` CLI for media generation, PDF/media analysis, transcription, and Deep Research.
- **`amphetamine`**: Controls macOS `amphetamine` CLI keep-awake sessions.
- **`yab-browser`**: Drives the Yab browser on macOS via its CLI/MCP tools.

### Upstream Skills (`skills.json`)
- **Git repos:** `find-skills` (`vercel-labs/skills`), `dithercn` (`opencoredev/dithercn`), `draw-icons` (`ronykax/skills`), `shadcn` (`shadcn-ui/ui`), `ui-design-brain` (`carmahhawwari/ui-design-brain`), `web-design-guidelines` (`vercel-labs/agent-skills`), `fix-layout-shift` & `write-swift` (`emilkowalski/skills`), `humanizer` (`blader/humanizer`), `codehygiene` (`brianbell-x/codehygiene`), and `limrun-xcode` (`limrun-inc/skills`).
- **CLI setup:** `rex` (`rex skill setup`). Warns cleanly and continues if `rex` isn't installed.

### Tracked Dependencies (`skills.json`)
- `opencode` (OpenCode V2)
- `antigravity` / `agy` (Google Antigravity CLI)
- `codexbar` (CodexBar CLI)
- `limrun-cli` (`lim`)
- `gemini-api` (Gemini API CLI)

## Checking OpenCode Model IDs

```bash
./install.sh --check-models
```

## Licenses & Credits

- Repository scripts, skills, and documentation: [MIT License](LICENSE).
- Bundled fonts in `fonts/`: SIL Open Font License (each font family's license is preserved in its folder).
- `skills/macos-craft/scripts/`: MIT-licensed Instruments `xctrace` scripts from `AvdLee/SwiftUI-Agent-Skill` (see `LICENSE-SwiftUI-Agent-Skill.txt`).
