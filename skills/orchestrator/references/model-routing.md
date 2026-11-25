# Model Routing Guide

Route tasks by **intent category** first, then resolve each category through its ordered fallback chain using live `openusage` headroom.

## Task Categories & Fallback Chains

| Category | Use For | Ordered Fallback Chain |
| :--- | :--- | :--- |
| `quick` | Mechanical edits, boilerplate, unit tests, small single-file fixes | `orch-sol` -> `orch-hydrogen` (`medium`) -> `orch-sonnet` |
| `visual-engineering` | Frontend UI, styling, layouts, interactive prototyping | `orch-hydrogen` (`high`) -> `orch-sonnet` -> `orch-sol` |
| `standard` | Multi-file features, spec-strict implementation, refactors | `orch-sonnet` -> `orch-sol` -> `orch-hydrogen` (`high`) |
| `deep` | Architecture, hard root-cause debugging, concurrency, security, plan gap-checks | `orch-astra` -> `orch-sonnet` -> `orch-hydrogen` (`xhigh`) |
| `review` | Read-only spec compliance & regression checks (prefer cross-family) | `orch-reviewer` (Sonnet) -> `orch-astra` (for Sonnet-written high-risk code) -> `orch-sol` |

When a provider pool nears its 5-hour limit or returns rate-limit errors, automatically skip to the next healthy subagent in that category's chain.

## Subagent Profiles

| Subagent | Underlying Model | Access Path | Strengths | Watchouts |
| :--- | :--- | :--- | :--- | :--- |
| `orch-sol` | GPT-6.2 Sol | OpenCode native | Lead orchestration, everyday coding, unit tests, fast refactors (~4x cheaper than Astra) | Escalate novel architecture or gnarly root-cause bugs to `deep` |
| `orch-astra` | GPT-6.2 Astra | OpenCode native | Complex architecture, hard debugging, concurrency/security, high-stakes plan gap-checks | Burns quota ~4x faster than Sol; reserve for `deep` tasks |
| `orch-sonnet` | Claude Sonnet 5.5 | OpenCode native | Multi-file implementation, strict spec adherence, long-horizon coding, cross-family review | Avoid spending on trivial mechanical edits when `quick` is healthy |
| `orch-hydrogen` | Gemini 4 Hydrogen (`gemini-4-hydrogen-high` default) | `agy` CLI via `scripts/run-agy.sh` | Parallel worker waves, frontend/UI prototyping, large-codebase synthesis (1M context), separate Google/Antigravity quota pool | Headless CLI only; no interactive prompts |
| `orch-reviewer` | Claude Sonnet 5.5 (read-only) | OpenCode native (`edit`/`shell` denied) | Independent spec & bug review from brief + diff without inheriting lead assumptions | Cannot edit files or run commands |

### Disabled / Future Models

- **Gemini 4 Neon (`gemini-4-neon-*` via `agy`)**: Currently unavailable in the user's `agy` CLI. Do NOT dispatch Neon tasks until enabled here and in `scripts/run-agy.sh`. Once available, Neon can be inserted as a top fallback in `standard` and `deep` for Antigravity quota.

## Thinking Effort for Gemini 4 Hydrogen (`agy`)

Pass `--model` to `scripts/run-agy.sh`:

- `gemini-4-hydrogen-low` or `gemini-4-hydrogen-medium`: quick file searches, boilerplate, small targeted fixes.
- `gemini-4-hydrogen-high` (default): everyday feature coding, debugging, frontend UI, test writing.
- `gemini-4-hydrogen-xhigh`: harder analysis, multi-file synthesis, or when OpenAI/Anthropic pools are constrained.

## Cross-Family Review Rule

For non-trivial code, prefer a reviewer from a different model family than the implementer to avoid shared blind spots:

- Implemented by `orch-sol` or `orch-astra` -> review with `orch-reviewer` (Sonnet) or `orch-hydrogen`.
- Implemented by `orch-sonnet` -> review with `orch-astra` (high-risk) or `orch-sol`.
- Implemented by `orch-hydrogen` -> review with `orch-reviewer` (Sonnet) or `orch-sol`.

## Quota-Aware Wind-Down Trigger

You may use up to the full 5-hour window for a task as long as you never leave incomplete or broken code:

1. **Healthy quotas:** Follow the first entry in each category's fallback chain.
2. **One provider tight:** Step down the category's fallback chain to a healthy provider pool.
3. **All usable pools near exhaustion:** Do not start a new wave. Enter `references/wind-down.md` immediately, verify and commit current work, and write `handoff.md`.

## Sources

- [OpenAI Models (GPT-6.2 Astra & Sol)](https://developers.openai.com/api/docs/models)
- [OpenAI GPT-6.2 System Card](https://deploymentsafety.openai.com/gpt-6-2-astra-sol)
- [Artificial Analysis: GPT-6.2 Astra & Sol](https://artificialanalysis.ai/articles/openai-has-the-2-model-in-the-intelligence-index-with-the-release-of-gpt-6-2-astra-and-gpt-6-2-sol)
- [OpenCode Console Models (Claude Sonnet 5.5)](https://opencode.ai/console/models)
- [Artificial Analysis: Coding Agents Comparison](https://artificialanalysis.ai/agents/coding-agents/comparisons/claude-code-vs-opencode)
- [Google DeepMind: Introducing Gemini 4 Hydrogen](https://blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-gemini-4-hydrogen/)
- [Google Antigravity CLI Headless Mode](https://antigravity.google/docs/cli/headless/)
- [Google Antigravity: Gemini 4 Neon](https://antigravity.google/blog/gemini-4-neon-in-google-antigravity/)
- [Oh My OpenAgent Orchestration Guide (Category Routing)](https://github.com/code-yeongyu/oh-my-openagent/blob/dev/docs/guide/orchestration.md)
