# OpenCode & Antigravity Orchestrator Skill

A lean, hybrid multi-agent orchestration skill and custom subagent pack for both [OpenCode V2](https://opencode.ai/docs/skills/) and [Google Antigravity](https://antigravity.google/docs/customization-discovery/) (App + `agy` CLI).

It turns your primary session (typically **GPT-6.2 Sol** in OpenCode, or **Gemini 4 Hydrogen** in Antigravity) into an explicit-invoke (`@orchestrator` / `/orchestrator`) coordinator that:
- Checks live provider usage with [OpenUsage CLI](https://github.com/janekbaraniewski/openusage) (`openusage export --output - --format json`) before planning and between waves.
- Routes tasks by **intent category** (`quick`, `visual-engineering`, `standard`, `deep`, `review`) with automatic quota fallback chains across **GPT-6.2 Sol**, **GPT-6.2 Astra**, **Claude Sonnet 5.5**, and **Gemini 4 Hydrogen** (bridging bidirectionally between `opencode run` and [Antigravity CLI (`agy`)](https://antigravity.google/docs/cli/headless/)).
- Plans first (with an optional read-only gap-check on big plans) and asks for approval before dispatching workers.
- Runs 2-3 disjoint modules in parallel and serializes shared contracts/glue files, coordinating via self-contained **briefs** (with a contract-challenge rule and Design-First Gate for high-risk slices), a compaction-safe **ledger**, and an append-only **message board**.
- Enforces **evidence discipline** (`direct` / `proxy` / `local` / `blocked`), **clean-context review**, **reviewer-only closure**, **30-line worker replies**, capability-first wave updates, and **decision-ready blocker briefs**.
- Winds down cleanly before exhausting your 5-hour window, commits verified work, and writes a **`handoff.md`** file so you can resume later or on another subscription without leaving broken code.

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
    └── orchestrator/                            # Shared skill bundle for both OpenCode & Antigravity
        ├── SKILL.md                             # Main skill (explicit-invoke only)
        ├── references/
        │   ├── model-routing.md                 # Category fallback chains & model strengths
        │   ├── templates.md                     # Ledger, message board, brief, report, decision brief, handoff
        │   └── wind-down.md                     # Clean stop & handoff protocol
        └── scripts/
            ├── check-usage.sh                   # Queries openusage export / blocks as JSON
            ├── init-workspace.sh                # Creates .opencode-orch/<run-id>/
            ├── run-agy.sh                       # Headless agy wrapper for Gemini 4 Hydrogen
            └── run-opencode.sh                  # Headless opencode run wrapper for Antigravity
```

## Install

```bash
chmod +x install.sh
./install.sh                    # Symlink into both OpenCode and Antigravity
# Or target one tool:
./install.sh --target opencode
./install.sh --target antigravity
```

- **OpenCode:** installs to `~/.config/opencode/skills/orchestrator` and `~/.config/opencode/agents/orch-*.md`.
- **Antigravity (App + `agy` CLI):** installs to `~/.gemini/config/skills/orchestrator` and `~/.gemini/config/agents/orch-*.md`.

### Verify Your OpenCode Model IDs

OpenCode provider prefixes depend on how you authenticated (for example `openai/...`, `anthropic/...`, `opencode/...`, or `github-copilot/...`). Run:

```bash
./install.sh --check-models
```

If your provider prefixes differ, update the `model:` line in `agents/orch-sol.md`, `agents/orch-astra.md`, `agents/orch-sonnet.md`, and `agents/orch-reviewer.md`.

## Usage

Because `disable-model-invocation: true` and `metadata.opencode/autoinvoke: false` are both set, normal sessions stay lightweight. Invoke the orchestrator explicitly whenever you want multi-agent execution:

- **In OpenCode:** `@orchestrator Add OAuth login and a settings page, keeping backend and frontend cleanly tested.`
- **In Antigravity (App or `agy` CLI):** `/orchestrator Add OAuth login and a settings page, keeping backend and frontend cleanly tested.`

To resume after a wind-down handoff (in a later window, on another subscription, or even switching between OpenCode and Antigravity):

```text
@orchestrator Resume from .opencode-orch/<run-id>/handoff.md and .opencode-orch/<run-id>/ledger.md
```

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
