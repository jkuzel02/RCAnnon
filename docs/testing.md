# Testing

## Prompt Tests

The prompt tests use the OpenAI Python SDK to call an OpenAI-compatible Chat Completions API.

Pytest loads `.env` from the repository root, and exported variables take precedence. The tests skip if `OPENAI_API_KEY` is missing. The default endpoint is `https://api.openai.com/v1` and the default model is `gpt-4o-mini`.

The rendered prompt, incident payload, and model response appear in the test output by default.

Baseline, Optimal, and MAS share one synthetic incident. The `invoice-worker` Pod cannot start because the `invoice-settings` ConfigMap lacks the `invoice-layout` key. The snapshot also includes separate networking, event, and telemetry evidence for the MAS tests.

### Baseline Prompt

Rejects a response that starts with `{` and ends with `}` after trimming whitespace.
Requires `configmap`, `invoice-settings`, and `invoice-layout` in the response. The keyword check ignores case and accepts `Config Map`.

```sh
uv run pytest tests/src/rcannon/prompts/test_baseline.py
```

### Optimal Prompt

Sends `temperature=0.0`, parses the response as JSON, and validates it against the RCA schema. It checks for `configmap`, `invoice-settings`, `invoice-worker`, `invoice-layout`, and `output_format` across the `supporting_evidence` entries.
The keyword check ignores case and accepts `Config Map` and typographic hyphens.

```sh
uv run pytest tests/src/rcannon/prompts/test_optimal.py
```

### MAS Prompts

Each specialist receives the full snapshot. Its test checks that the response matches the schema, identifies the expected finding, and stays in scope. The Report Synthesizer receives the same snapshot with hand-written specialist reports and produces one report for the shared incident, which is validated against the RCA schema.

```sh
uv run pytest tests/src/rcannon/prompts/mas
```

An end-to-end test chaining live specialist responses is planned. See the
[MAS prompt guide](prompts.md#multi-agent-system-mas).
