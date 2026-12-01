# Testing

## Kind Integration Tests

Run from the repository root with Docker running and `uv`, `kind`, and `kubectl` installed:

```sh
uv run pytest tests/examples
```

Each test creates a temporary Kind cluster with its own kubeconfig and tears it down on completion, including when a check fails.

### Kind Startup

Kind should start with the lab config and kubectl should see a *Ready* node.

Run single test with:

```sh
uv run pytest tests/examples/k8s/test_kind.py
```

### Metrics Server

Kustomize overlay should deploy successfully and `kubectl top nodes` should report CPU and memory usage.

Run single test with:

```sh
uv run pytest tests/examples/k8s/test_metrics_server.py
```

### Collector RBAC

The collector should be able to read pods and pod logs in `demo` namespace and list storage classes. The test also checks denials for Secret reads, pod exec, pod creation, storage class deletion, and pod listing in `default` namespace.

Run single test with:

```sh
uv run pytest tests/examples/k8s/test_rbac.py
```

## Scenarios Lifecycle

Kubernetes should accept the manifests for scenarios `01` through `16` and eventually remove all their namespaces.

Run single test with:

```sh
uv run pytest tests/examples/scenarios/test_scenarios.py
```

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
