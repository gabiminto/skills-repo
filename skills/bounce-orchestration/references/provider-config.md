# Provider Configuration

## Supported Providers

### Gemini (Antigravity)

| Setting | Default | Env Var |
|---|---|---|
| Model | `gemini-4-hydrogen-xhigh` | `BOUNCE_GEMINI_MODEL` |
| CLI | `agy` | Must be on `PATH` |
| Quota source | `agy -p /usage --output-format json` | — |
| Quota fields | `remaining_fraction` on 5h + weekly buckets | — |

Available Gemini models (by thinking effort):
- `gemini-4-hydrogen-low` — quick file searches, boilerplate
- `gemini-4-hydrogen-medium` — small targeted fixes
- `gemini-4-hydrogen-high` — everyday coding, debugging, UI
- `gemini-4-hydrogen-xhigh` — multi-file synthesis, hard analysis

### Sol (OpenCode / OpenAI)

| Setting | Default | Env Var |
|---|---|---|
| Model | `openai/gpt-6.2-sol` | `BOUNCE_SOL_MODEL` |
| CLI | `opencode` | Must be on `PATH` |
| Quota source | `codexbar usage --provider codex --format json` | — |
| Quota fields | `usage.primary.usedPercent` (5h) + `usage.secondary.usedPercent` (7d) | — |

### Adding a Provider

To add a new provider (e.g., Claude via Antigravity's 3p pool):

1. Define a quota-check function in `run.py`:
   ```python
   def claude_quota():
       # Parse agy /usage for the "Claude and GPT models" group
       ...
       return available, detail_string
   ```

2. Define the CLI command:
   ```python
   CLAUDE = ["agy", "--model", "claude-sonnet-4-6", "--mode", "auto",
             "--output-format", "stream-json", "-p"]
   ```

3. Add to the `routes` list in `main()`:
   ```python
   routes = [
       ("gemini", gemini_quota, GEMINI),
       ("claude", claude_quota, CLAUDE),
       ("sol", sol_quota, SOL),
   ]
   ```

Providers are tried in list order. Put the preferred/cheapest provider first.

## Quota Semantics

> [!WARNING]
> Different providers report quota differently. Never assume.

- **Antigravity (`agy -p /usage`)**: Reports **remaining** fraction.
  `1.0` = 100% remaining (unused). `0.0` = exhausted.
- **CodexBar Codex (`usage.primary.usedPercent` / `usage.secondary.usedPercent`)**: Reports **used** percentage (`0` = full/unused, `100` = exhausted). Compute `remaining = 100 - usedPercent`.
- Set `CODEXBAR_DISABLE_KEYCHAIN_ACCESS=1` on macOS for unattended runs.

The supervisor checks `remaining >= MIN_QUOTA_PCT` for both windows before
dispatching a wave.
