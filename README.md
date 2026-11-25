# OpenCode & Antigravity Orchestrator Skills

A lean, hybrid multi-agent orchestration suite and custom subagent pack for both [OpenCode V2](https://opencode.ai/docs/skills/) and [Google Antigravity](https://antigravity.google/docs/customization-discovery/) (App + `agy` CLI), with native **Rex terminal pane** visibility and a live **Progress Update Server**.

## Included Skills

1. **`orchestrator`** (`@orchestrator` / `/orchestrator`) — Interactive plan-first multi-agent orchestration:
   - Checks live quota via `agy -p /usage` and [OpenUsage CLI](https://github.com/janekbaraniewski/openusage) (`--source daemon`).
   - Routes tasks by **intent category** (`quick`, `visual-engineering`, `standard`, `deep`, `review`) with automatic quota fallback chains across **GPT-6.2 Sol**, **GPT-6.2 Astra**, **Claude Sonnet 5.5**, and **Gemini 4 Hydrogen**.
   - Opens visible, labeled **Rex panes** for each spawned agent (**OpenCode** for GPT/Anthropic agents, **Antigravity CLI** for Google Gemini agents) plus a dedicated **Progress Update Server** Rex pane.
   - Coordinates 2-3 disjoint parallel workers via self-contained **briefs**, a compaction-safe **ledger**, and an append-only **message board**, with clean-context review, reviewer-only closure, and clean wind-down to `handoff.md`.
2. **`bounce-orchestration`** (`@bounce-orchestration` / `/bounce-orchestration`) — Unattended multi-provider bounce loop:
   - Always confirms an explicit **end time (`cutoff`)** and scope before launching.
   - Generates a locked Python supervisor (`run.py`) that alternates bounded waves in visible **Rex panes** between **Antigravity CLI (`agy`)** for Google Gemini and **OpenCode (`opencode run`)** for GPT-6.2 Sol based on live quota.
   - Auto-launches the **Progress Update Server** Rex pane (default port `8765`) displaying live usage bars, activation timers, wave metrics, `handoff.md` / `ledger.md` / `message-board.md`, and live buttons/date-picker to adjust the bounce end time without restarting the supervisor.
   - Includes a no-progress `HALF_OPEN` circuit breaker, periodic cross-provider review waves, exponential backoff, a git safety backup ref, and `--wait-for-sol-80` handoff.

## Repository Layout

```text
.
├── install.sh                                   # Global installer (--target all|opencode|antigravity)
├── agents/                                      # OpenCode V2 subagents (~/.config/opencode/agents/)
│   ├── orch-sol.md                              # GPT-6.2 Sol everyday worker
│   ├── orch-astra.md                            # GPT-6.2 Astra architecture & hard-bug worker
│   ├── orch-sonnet.md                           # Claude Sonnet 5.5 multi-file worker
│   ├── orch-reviewer.md                         # Independent read-only spec & code reviewer
│   └── orch-hydrogen.md                         # Bridge subagent invoking agy CLI (Gemini 4 Hydrogen)
├── agents-antigravity/                          # Antigravity subagents (~/.gemini/config/agents/)
│   ├── orch-hydrogen.md                         # Native Antigravity worker
│   ├── orch-reviewer.md                         # Independent read-only reviewer (commandExecutionPolicy: off)
│   └── orch-opencode.md                         # Bridge subagent invoking opencode run headlessly
└── skills/
    ├── orchestrator/                            # Interactive hybrid orchestrator (explicit-invoke only)
    │   ├── SKILL.md
    │   ├── references/
    │   │   ├── model-routing.md                 # Category fallback chains & model strengths
    │   │   ├── templates.md                     # Ledger, message board, brief, report, decision brief, handoff
    │   │   └── wind-down.md                     # Clean stop & handoff protocol
    │   └── scripts/
    │       ├── check-usage.sh                   # Queries agy -p /usage + openusage export (--source daemon)
    │       ├── init-workspace.sh                # Creates .opencode-orch/<run-id>/
    │       ├── progress-server.py               # Live web dashboard (usage, timers, progress, live cutoff editor)
    │       ├── start-progress-server.sh         # Launches progress-server.py in a dedicated Rex pane
    │       ├── run-in-rex.sh                    # Reusable Rex pane runner (--focus=false --keep-open --wait)
    │       ├── run-agy.sh                       # Headless agy wrapper (auto-opens Antigravity Rex pane)
    │       └── run-opencode.sh                  # Headless opencode run wrapper (auto-opens OpenCode Rex pane)
    └── bounce-orchestration/                    # Unattended overnight bounce loop (explicit-invoke only)
        ├── SKILL.md
        ├── references/
        │   ├── provider-config.md               # Provider quota semantics & adding new routes
        │   └── handoff-template.md              # Cross-provider bounce handoff template
        └── scripts/
            └── generate-supervisor.sh           # Generates run.py, .env, cutoff, and run scaffolding
```

## Install

```bash
chmod +x install.sh
./install.sh                    # Symlink both skills & subagents into OpenCode and Antigravity
# Or target one tool:
./install.sh --target opencode
./install.sh --target antigravity
```

- **OpenCode:** installs to `~/.config/opencode/skills/{orchestrator,bounce-orchestration}` and `~/.config/opencode/agents/orch-*.md`.
- **Antigravity (App + `agy` CLI):** installs to `~/.gemini/config/skills/{orchestrator,bounce-orchestration}` and `~/.gemini/config/agents/orch-*.md`.

### Verify Your OpenCode Model IDs

OpenCode provider prefixes depend on how you authenticated (for example `openai/...`, `anthropic/...`, `opencode/...`, or `github-copilot/...`). Run:

```bash
./install.sh --check-models
```

If your provider prefixes differ, update the `model:` line in `agents/orch-sol.md`, `agents/orch-astra.md`, `agents/orch-sonnet.md`, and `agents/orch-reviewer.md`.

## Usage

Both skills set `disable-model-invocation: true` and `metadata.opencode/autoinvoke: false` so normal sessions stay lightweight:

- **Interactive orchestration:** `@orchestrator <goal>` (OpenCode) or `/orchestrator <goal>` (Antigravity).
- **Overnight bounce loop:** `@bounce-orchestration <goal>` (OpenCode) or `/bounce-orchestration <goal>` (Antigravity) — the agent will confirm your end time (`cutoff`) and scope before generating and launching `run.py`.
- **Progress dashboard:** Open the URL saved in `.opencode-orch/<run-id>/progress-url.txt` (default port `8765`) to monitor usage limits, activation timers, live progress, and adjust the end time on the fly.
- **Resume from handoff:** `@orchestrator Resume from .opencode-orch/<run-id>/handoff.md and .opencode-orch/<run-id>/ledger.md`.

## Category Routing Summary

| Category | Primary -> Fallbacks | Typical Work |
| :--- | :--- | :--- |
| `quick` | [GPT-6.2 Sol](https://developers.openai.com/api/docs/models) -> Gemini 4 Hydrogen (`medium`) -> Claude Sonnet 5.5 | Everyday coding, unit tests, boilerplate, small fixes |
| `visual-engineering` | [Gemini 4 Hydrogen](https://blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-gemini-4-hydrogen/) (`high`) -> Claude Sonnet 5.5 -> GPT-6.2 Sol | Frontend UI, styling, interactive prototyping |
| `standard` | [Claude Sonnet 5.5](https://opencode.ai/console/models) -> GPT-6.2 Sol -> Gemini 4 Hydrogen (`high`) | Multi-file features, spec-strict edits, refactors |
| `deep` | [GPT-6.2 Astra](https://developers.openai.com/api/docs/models) -> Claude Sonnet 5.5 -> Gemini 4 Hydrogen (`xhigh`) | Architecture, hard debugging, security/concurrency, plan gap-checks |
| `review` | `orch-reviewer` (read-only) -> GPT-6.2 Astra -> GPT-6.2 Sol | Cross-family spec compliance & regression checks |

### Enabling Gemini 4 Neon Later

[Gemini 4 Neon](https://antigravity.google/blog/gemini-4-neon-in-google-antigravity/) is currently guarded off in `skills/orchestrator/scripts/run-agy.sh` and marked unavailable in `skills/orchestrator/references/model-routing.md`. Once `agy models` exposes `gemini-4-neon-*` on your account, remove the guard in `run-agy.sh` and add Neon to the `standard` / `deep` fallback chains.
