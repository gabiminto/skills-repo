# OpenCode Orchestrator Skill

A lean, hybrid multi-agent orchestration skill and custom subagent pack for [OpenCode V2](https://opencode.ai/docs/skills/).

It turns your primary session (typically **GPT-6.2 Sol**) into an explicit-invoke (`@orchestrator`) coordinator that:
- Checks live provider usage with [OpenUsage CLI](https://github.com/janekbaraniewski/openusage) (`openusage export --output - --format json`) before planning and between waves.
- Plans first and asks for approval before dispatching workers.
- Runs independent tasks in parallel and dependent tasks sequentially using file-based **briefs**, a compaction-safe **ledger**, and a shared **message board**.
- Routes tasks across **GPT-6.2 Sol**, **GPT-6.2 Astra**, **Claude Sonnet 5.5**, and **Gemini 4 Hydrogen** (spawned headlessly via the [Antigravity CLI (`agy`)](https://antigravity.google/docs/cli/headless/)).
- Winds down cleanly before exhausting your 5-hour window, commits verified work, and writes a **`handoff.md`** file so you can resume later or on another subscription without leaving broken code.

## Repository Layout

```text
.
├── install.sh                                   # Global installer for ~/.config/opencode/
├── agents/
│   ├── orch-sol.md                              # GPT-6.2 Sol everyday worker
│   ├── orch-astra.md                            # GPT-6.2 Astra architecture & hard-bug worker
│   ├── orch-sonnet.md                           # Claude Sonnet 5.5 multi-file worker
│   ├── orch-reviewer.md                         # Read-only spec & code reviewer
│   └── orch-hydrogen.md                         # Bridge subagent invoking agy CLI (Gemini 4 Hydrogen)
└── skills/
    └── orchestrator/
        ├── SKILL.md                             # Main skill (opencode/autoinvoke: false)
        ├── references/
        │   ├── model-routing.md                 # Model strengths & quota fallback rules
        │   ├── templates.md                     # Ledger, message board, brief, report, handoff formats
        │   └── wind-down.md                     # Clean stop & handoff protocol
        └── scripts/
            ├── check-usage.sh                   # Queries openusage export / blocks as JSON
            ├── init-workspace.sh                # Creates .opencode-orch/<run-id>/
            └── run-agy.sh                       # Headless agy wrapper for Gemini 4 Hydrogen
```

## Install

```bash
chmod +x install.sh
./install.sh
```

This symlinks the skill into `~/.config/opencode/skills/orchestrator` and the subagents into `~/.config/opencode/agents/orch-*.md`, so edits committed in this repo take effect immediately after restarting OpenCode.

### Verify Your Model IDs

OpenCode provider prefixes depend on how you authenticated (for example `openai/...`, `anthropic/...`, `opencode/...`, or `github-copilot/...`). Run:

```bash
./install.sh --check-models
```

If your provider prefixes differ, update the `model:` line in `agents/orch-sol.md`, `agents/orch-astra.md`, `agents/orch-sonnet.md`, and `agents/orch-reviewer.md`.

## Usage

Because `metadata.opencode/autoinvoke` is set to `false`, normal OpenCode sessions stay lightweight. Invoke the orchestrator explicitly whenever you want multi-agent execution:

```text
@orchestrator Add OAuth login and a settings page, keeping backend and frontend cleanly tested.
```

To resume after a wind-down handoff (in a later window or on a different subscription):

```text
@orchestrator Resume from .opencode-orch/<run-id>/handoff.md and .opencode-orch/<run-id>/ledger.md
```

## Model Routing Summary

| Subagent | Model | Primary Role |
| :--- | :--- | :--- |
| `orch-sol` | [GPT-6.2 Sol](https://developers.openai.com/api/docs/models) | Lead orchestration, everyday coding, unit tests, fast refactors (~4x lower cost than Astra) |
| `orch-astra` | [GPT-6.2 Astra](https://developers.openai.com/api/docs/models) | Architecture, hard root-cause debugging, concurrency/security-critical changes |
| `orch-sonnet` | [Claude Sonnet 5.5](https://opencode.ai/console/models) | Multi-file feature work, strict spec adherence, cross-family code review |
| `orch-hydrogen` | [Gemini 4 Hydrogen](https://blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-gemini-4-hydrogen/) (via `agy`) | Parallel worker waves, frontend/UI prototyping, large-codebase research (1M context), separate Google quota pool |
| `orch-reviewer` | Claude Sonnet 5.5 (read-only) | Post-wave spec compliance and bug/regression review (`edit` and `shell` denied) |

### Enabling Gemini 4 Neon Later

[Gemini 4 Neon](https://antigravity.google/blog/gemini-4-neon-in-google-antigravity/) is currently guarded off in `skills/orchestrator/scripts/run-agy.sh` and marked unavailable in `skills/orchestrator/references/model-routing.md`. Once `agy models` exposes `gemini-4-neon-*` on your account, remove the guard in `run-agy.sh` and add `orch-neon.md` (or allow `--model gemini-4-neon-high`).
