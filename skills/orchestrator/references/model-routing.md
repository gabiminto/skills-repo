# Model Routing Guide

Use this guide to pick the right subagent for each task based on strengths, cost/quota efficiency, and current `openusage` headroom.

## Active Subagents

| Subagent | Underlying Model | Access Path | Best Used For | Avoid Using For |
| :--- | :--- | :--- | :--- | :--- |
| `orch-sol` | GPT-6.2 Sol | OpenCode native | Lead orchestration, everyday implementation, unit tests, targeted refactors, boilerplate | Deep novel architecture or gnarly multi-system debugging when Astra is available |
| `orch-astra` | GPT-6.2 Astra | OpenCode native | Complex architecture & system design, hard root-cause debugging, concurrency/security-critical changes, high-stakes final reviews | Routine edits or mechanical scaffolding (burns quota ~4x faster than Sol) |
| `orch-sonnet` | Claude Sonnet 5.5 | OpenCode native | Multi-file feature implementation, strict spec adherence, long-horizon coding, cross-family code review of GPT/Gemini changes | Trivial one-file edits when a cheaper pool has plenty of headroom |
| `orch-hydrogen` | Gemini 4 Hydrogen (`gemini-4-hydrogen-high` default) | `agy` CLI via `scripts/run-agy.sh` | Parallel worker waves, frontend/UI prototyping, large-codebase exploration/synthesis (1M context), fast iterative coding on a separate Google/Antigravity quota pool | Tasks needing interactive terminal prompts or models unavailable in `agy` |
| `orch-reviewer` | Claude Sonnet 5.5 (default) or GPT-6.2 Astra | OpenCode native (read-only) | Spec compliance and bug/regression review after each wave or before handoff | Editing files (edit and shell tools are denied) |

### Disabled / Future Models

- **Gemini 4 Neon (`gemini-4-neon-*` via `agy`)**: Currently unavailable in the user's `agy` CLI. Do NOT dispatch Neon tasks until the user enables it here. Once available, Neon will sit between Gemini 4 Hydrogen and frontier reasoning models for mid-to-heavy Antigravity tasks.

## Thinking Effort for Gemini 4 Hydrogen (`agy`)

Pass `--model` to `scripts/run-agy.sh`:

- `gemini-4-hydrogen-low` or `gemini-4-hydrogen-medium`: quick file searches, boilerplate, small targeted fixes.
- `gemini-4-hydrogen-high` (default): everyday feature coding, debugging, frontend UI, test writing.
- `gemini-4-hydrogen-xhigh`: harder analysis, multi-file synthesis, or when OpenAI/Anthropic pools are constrained.

## Cross-Family Review Rule

When reviewing non-trivial code, prefer a reviewer from a different model family than the implementer:

- Implemented by `orch-sol` or `orch-astra` -> review with `orch-reviewer` (Sonnet) or `orch-hydrogen`.
- Implemented by `orch-sonnet` -> review with `orch-astra` (for high-risk changes) or `orch-sol`.
- Implemented by `orch-hydrogen` -> review with `orch-reviewer` (Sonnet) or `orch-sol`.

## Quota-Aware Fallback Order

You are allowed to use the full 5-hour window for a task as long as you never leave incomplete or broken code.

1. **Healthy quotas across providers:** Route strictly by task strength above.
2. **One provider approaching its 5-hour limit (or returning rate-limit errors):**
   - OpenAI (`sol` / `astra`) tight -> shift coding & reviews to `orch-sonnet` and `orch-hydrogen`.
   - Anthropic (`sonnet`) tight -> shift coding to `orch-sol` / `orch-hydrogen` and heavy reviews to `orch-astra`.
   - Antigravity (`agy` / `hydrogen`) tight -> keep work on OpenCode native agents (`orch-sol`, `orch-sonnet`, `orch-astra`).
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
