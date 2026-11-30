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

The Base and Optimal tests send a synthetic incident where a Pod cannot start because its `checkout-settings` ConfigMap is missing.

### Base Prompt

Checks that the response at least identifies the missing ConfigMap.

```sh
uv run pytest tests/src/rcannon/prompts/test_base.py
```

### Optimal Prompt

Sends `temperature=0.0` with the API request. Parses the response as JSON, validates it against the RCA schema, and checks that `cause` identifies the missing `checkout-settings` ConfigMap.

```sh
uv run pytest tests/src/rcannon/prompts/test_optimal.py
```

### MAS Prompts

The Configuration Specialist test sends a Pod and a ConfigMap. It checks
that the report identifies the volume field that references a missing key.

```sh
uv run pytest tests/src/rcannon/prompts/test_mas/test_configuration.py
```

The remaining specialist tests, Report Synthesizer test, and end-to-end MAS
tests are planned. See the [MAS prompt guide](prompts.md#multi-agent-system-mas).
