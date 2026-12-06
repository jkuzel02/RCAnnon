# RCAnnon Architecture

RCAnnon is a pure Python Kubernetes root cause analysis (RCA) service under `src/`. It provides a single ASGI application (`rcannon.server:create_app`) on port `8000` with a stateless Web UI (`/`), a bearer-authenticated FastAPI REST API (`/api`), and an opt-in local-only FastMCP server (`/mcp`), backed by three selectable LangGraph workflows (**Quick** / `base`, **Balanced** / `optimal`, and **Deep** / `mas`). See [Using RCAnnon](usage.md) for interface usage and examples.

![RCAnnon Architecture](diagrams/architecture.svg)

*Diagram source: [diagrams/architecture.drawio](diagrams/architecture.drawio)*

## Design Goals

- **Flexible Deployment:** Run RCAnnon standalone with Python (`uv` + `uvicorn rcannon.server:create_app --factory`), with Docker Compose (`Dockerfile` + `compose.yaml` and `compose.local-mcp.yaml` for Linux host-network `/mcp`), or directly inside a Kubernetes cluster (`ghcr.io/jkuzel02/rcannon` with read-only RBAC). All deployment modes share the same environment variables (`OPENAI_API_KEY`, optional `OPENAI_BASE_URL` and `OPENAI_MODEL`, `RCANNON_API_TOKEN`, `RCANNON_ALLOWED_NAMESPACES`, and `RCA_KUBECONFIG_FILE` when running outside a cluster).
- **Single ASGI Server (Port `8000`):**
  - **Web UI (`/`):** Stateless run-and-view web interface that submits same-origin requests to `/ui/analyze` while keeping `RCANNON_API_TOKEN` server-side.
  - **REST API (`/api`):** `POST /api/analyze`, `GET /api/workflows`, `GET` / `PUT /api/workflows/default`, and `GET /api/health`.
  - **Local MCP Server (`/mcp`, Streamable HTTP):** Opt-in local-only server exposing `analyze_incident`, `list_workflows`, and `collect_evidence`.
- **Stateless Evidence + Selectable Workflows:** For one allowlisted namespace, the Kubernetes Evidence Service collects a read-only snapshot in memory (Pods, Services, ConfigMaps, events, pod/container logs, pod metrics when available, and status-based checks with no active probes), redacts ConfigMap values, and never reads Secrets, runs `exec`, or mutates resources.

## Runtime Flow

1. **Request (`/`, `/api`, or `/mcp`):** A caller selects a workflow (`base`, `optimal`, or `mas`)—or uses the configured default—and targets one allowlisted namespace in the configured cluster.
2. **Collect Evidence:** The Kubernetes Evidence Service gathers the read-only namespace snapshot in memory and redacts ConfigMap values.
3. **Run Workflow:** `LangGraph` executes the selected workflow against the OpenAI-compatible model provider and returns free text in Baseline or a model output validated against the RCA JSON shape in Optimal and MAS.

In the implemented workflows, Optimal sends the incident context to one model call. MAS sends relevant evidence to the Configuration, Networking, Events, and Telemetry specialists in parallel. The Report Synthesizer then combines the available reports with the full incident snapshot. See the [prompt inputs and RCA format](prompts.md).

## Repository Layout

- `src/rcannon/`: Architecture v2 application package (implemented Kubernetes Evidence Service, `LangGraph` workflows, `RCAnnonService`, `FastAPI` REST API, and local-only `FastMCP` server).
- `src/rcannon/prompts/`: System prompts for Baseline (`baseline.txt`), Optimal (`optimal.md`), and MAS (`mas/*.md`).
- `examples/scenarios/`: 16 minimal Kubernetes incident scenarios (`01`–`16`) in isolated `rca-NN` namespaces.
- `tests/src/rcannon/prompts/`: Direct, model-backed tests for Baseline, Optimal, and MAS.
- `tests/benchmarks/`: Opt-in same-snapshot benchmark runner and pytest entry that calls `RCAnnonService.collect_evidence` and `AnalysisService.analyze_with_metrics`, validates the RCA JSON schema, and records comparison metrics against `examples/scenarios/NN/rca.json`.
- `examples/k8s/`: Minimal `kind` lab (`metrics-server` + read-only RBAC).
