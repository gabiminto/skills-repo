# Wind-Down & Handoff Protocol

Using the full 5-hour usage window is fine, **as long as you never leave half-finished or broken code behind**. Trigger this protocol whenever remaining quota is too low to safely start, verify, and commit the next wave.

## When to Wind Down

Enter wind-down immediately if any of these occur:

- `scripts/check-usage.sh` shows all usable providers for the next task are near their 5-hour limit or projected to exhaust mid-wave.
- Multiple providers return rate-limit / quota-exceeded errors.
- A large task wave would clearly outlast remaining headroom before tests and review can run.

## Wind-Down Checklist

1. **Stop dispatching new tasks.** Do not launch another wave.
2. **Resolve in-flight work cleanly:**
   - If an active task is nearly complete and headroom remains, let it finish and run its verification command.
   - If a partial edit cannot be completed cleanly, revert those incomplete changes (`git checkout -- <files>`) and note what was attempted in `handoff.md`. Never commit broken or half-wired code.
3. **Run the verification suite** (tests, typecheck, or build) on the current working tree to confirm everything committed so far is green.
4. **Commit verified work** with a clear checkpoint message (for example, `chore(orch): checkpoint completed tasks T1-T2 before handoff`).
5. **Update `ledger.md`** with final statuses and commit SHAs for every completed task, and mark unfinished tasks as `deferred`.
6. **Write `<run-dir>/handoff.md`** using the template in `references/templates.md`. Include:
   - Exact branch name and `HEAD` commit SHA.
   - Verification command and proof that the tree is clean and passing.
   - Completed tasks vs. remaining tasks (with ready brief paths if already drafted).
   - Key decisions and gotchas from `message-board.md`.
   - Exact one-line resume instruction for the user's next session or alternate subscription.
7. **Report to the user** with a brief summary: what shipped, where `handoff.md` lives, and the exact command/prompt to resume later.
