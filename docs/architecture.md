# RCAnnon Architecture v2

RCAnnon v2 is a Kubernetes root cause analysis (RCA) service under `src/`. It provides a single ASGI application (`rcannon.server:create_app`) on port `8000` with a bearer-authenticated FastAPI REST API (`/api`) and an opt-in local-only FastMCP server (`/mcp`), backed by three selectable LangGraph workflows (`base`, `optimal`, and `mas`). The Kubernetes evidence collector, `AnalysisService`, shared `RCAnnonService`, REST API, and local-only MCP server are implemented; Compose deployment, browser UI, and telemetry are planned.

![RCAnnon v2 Architecture](diagrams/architecture.svg)

## Design Goals

- **Zero-friction Docker usage (planned):** Single `Dockerfile` + single `compose.yaml` with minimal `.env` configuration (`OPENAI_API_KEY`, optional `OPENAI_BASE_URL` and `OPENAI_MODEL` as in `.env.example`) and mounted `kubeconfig`. Compose deployment, browser UI, and telemetry are pending.
- **Single ASGI Server (Port `8000`):**
  - **REST API (`/api`):** Clean HTTP endpoints without OpenAI `/v1/chat/completions` emulation:
    - `POST /api/analyze` — run RCA for a target namespace (supports per-request `workflow`: `base` | `optimal` | `mas`)
    - `GET /api/workflows` — list available workflows
    - `GET` / `PUT /api/workflows/default` — inspect or switch the default workflow (useful before running planned `pytest` benchmarks)
    - `GET /api/health` — liveness check
  - **MCP Server (`/mcp`, Streamable HTTP):** Exposes 3 core tools for AI coding assistants:
    - `analyze_incident`, `list_workflows`, and `collect_evidence`
- **Stateless Evidence + Selectable Workflows:** The Kubernetes Evidence Service collects a read-only, secret-redacted namespace snapshot per criteria (`manifests`, `events`, `logs`, `metrics`, `checks`) in memory and routes evidence to the selected `LangGraph` workflow (`base`, `optimal`, or `mas`) backed by an OpenAI-compatible model provider.
- **Privacy-Safe Telemetry & Comprehensible Logging:**
  - **OpenTelemetry (`OTLP`):** Exports correlated traces and metrics across `/api`, `/mcp`, `Kubernetes Evidence`, and `LangGraph` workflow/model calls (latency, token usage, coverage, and outcome status) while stripping raw prompts, pod logs, kubeconfig contents, and credentials. Telemetry export never blocks diagnostics if no collector is configured or reachable.
  - **Application Logging (`logger`):** Uses Python's `logger` (`logging`) library to emit structured, comprehensible application logs for request lifecycle, evidence collection, workflow execution, and error diagnostics (scrubbed of secrets).

## Runtime Flow

> [!NOTE]
> A `detailed-architecture.svg` diagram will be added once the `src/` service and LangGraph workflow execution paths are implemented.

1. **Request (`/api` or `/mcp`):** A caller selects a workflow (`base`, `optimal`, or `mas`)—or uses the configured default—and targets a cluster/namespace.
2. **Collect Evidence:** The Kubernetes Evidence Service gathers manifests, events, logs, metrics (`metrics.k8s.io`), and diagnostic checks read-only and redacts secrets in memory.
3. **Run Workflow:** `LangGraph` executes the selected workflow against the OpenAI-compatible model provider and returns free text in Baseline or a validated `RCA` report in Optimal and MAS.

In the implemented workflows, Optimal sends the incident context to one model call. MAS sends relevant evidence to the Configuration, Networking, Events, and Telemetry specialists in parallel. The Report Synthesizer then combines the available reports with the full incident snapshot. See the [prompt inputs and RCA format](prompts.md).

## Repository Layout (`v2` Reset)

- `src/rcannon/`: Architecture v2 application package (implemented Kubernetes Evidence Service, `LangGraph` workflows, `RCAnnonService`, `FastAPI` REST API, and local-only `FastMCP` server; planned `OpenTelemetry` + `logger` observability).
- `src/rcannon/prompts/`: System prompts for Baseline (`baseline.txt`), Optimal (`optimal.md`), and MAS (`mas/*.md`).
- `examples/scenarios/`: 16 minimal Kubernetes incident scenarios (`01`–`16`) in isolated `rca-NN` namespaces.
- `tests/src/rcannon/prompts/`: Direct, model-backed tests for Baseline, Optimal, and MAS.
- `tests/benchmarks/`: Planned suite that calls the Docker `/api`, validates the RCA JSON schema, and scores against `examples/scenarios/NN/rca.json`.
- `examples/k8s/`: Minimal `kind` lab (`metrics-server` + read-only RBAC).
