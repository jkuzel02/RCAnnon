# Testing

Currently, the repository is in its **Architecture v2** reset phase: the v1 `rca/` package has been removed, and `tests/prompt_checks/` runs self-contained prompt and schema contract tests before the new application is built under `src/`.

## Prompt Validation Tests (Offline)

```sh
uv run --no-sync pytest tests/prompt_checks -rx
```

This verifies:
- All 6 prompts (`base.md`, `optimal.md`, `mas/*.md` — currently in `prompts/`, planned to move under `src/`) exist and match expected inventory.
- All 16 scenario fixtures (`scenarios/01`–`scenarios/16`) and `tests/prompt_checks/expectations.json` validate cleanly against the `CASE` / `RCA` JSON schemas.
- Specialist prompt rules reject fabricated findings when input sources (`events`, `logs`, `checks`, `metrics`) are empty.

## Live Prompt Smoke Checks (Optional)

Set `OPENAI_API_KEY` and run against any OpenAI-compatible endpoint:

```sh
uv run --no-sync python -m tests.prompt_checks.run --case 16
```

## Live Benchmark Suite (Planned)

Once `src/` is implemented, `tests/benchmarks/` (excluded from default offline CI) will run against the Docker `/api` (selecting `base`, `optimal`, or `mas` via `/api/workflows/default` or per request), validate the `RCA` JSON schema, and score results against `scenarios/01`–`scenarios/16` (`rca.json`).
