# Handoff Template

Use this template for the initial `handoff.md` and update it after each wave.

```markdown
# Bounce Orchestration Handoff

- **Project:** /path/to/project
- **Branch:** dev
- **Base Commit:** abc1234

## Approved Scope

- Continue unattended until <cutoff time>.
- <Describe what the agent should work on>.
- No pushes / releases / merges to main / account sign-ins / destructive resets.
  (Or: "commit and push on every version change" — match the project's AGENTS.md.)
- Leave existing version changes intact; do not add another version bump that
  would require a push before morning.

## Current Checkpoint

**W<N> verified (<time>):** <What was just completed, with evidence references.>

Next: <Exactly what the next wave should do.>

## Verification Commands

- Typecheck: `bun ./node_modules/typescript/bin/tsc --noEmit`
- Tests: `bun test`
- Build: `bun scripts/build.ts`
- (Adapt to the project's actual commands from AGENTS.md.)

## Key Decisions

- <Any ruling or constraint the next wave needs to know.>
```

## Tips

- **Be specific about the next task.** Vague handoffs waste the first few
  minutes of each wave re-discovering what to do.
- **Reference evidence paths.** Point to `reports/` files so the next wave can
  verify claims without re-running expensive checks.
- **Keep it under 2 pages.** The handoff is read at the start of every wave —
  conciseness saves context.
- **Update the checkpoint section every wave.** Replace the previous checkpoint
  with the latest, keeping only the most recent completed work summary and the
  next task.
