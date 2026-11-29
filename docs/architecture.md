# RCAnnon Architecture v2

RCAnnon v2 is a minimal, Docker-first Kubernetes Root Cause Analysis (RCA) service being built under `src/`. It exposes both an HTTP/cURL API (FastAPI) and an MCP server (FastMCP) so users and AI coding assistants (Antigravity, Codex, Claude Code, and similar tools) can run and compare the three LangGraph workflows (`base`, `optimal`, `mas`) against a target Kubernetes cluster with minimal setup.

![RCAnnon v2 Architecture](diagrams/architecture.svg)

[Editable Draw.io source](diagrams/architecture.drawio)

## Design Goals

- **Zero-friction Docker usage:** Run the container with your `OPENAI_API_KEY` and target `kubeconfig` without needing to understand internal service wiring.
- **Dual interface (`FastAPI` + `FastMCP`):** Query RCAnnon directly via `curl` / HTTP (`/v1`, `/api/v1`) or connect it as an MCP server in an AI coding assistant, with workflow selection (`base`, `optimal`, `mas`) exposed on both interfaces.
- **Same proven stack:** Python `3.12` (`uv`), `FastAPI` / `FastMCP`, `LangGraph`, `SQLite` (lightweight persistence for snapshots and runs), the official `kubernetes` Python client (read-only), and an OpenAI-compatible model provider.

## Runtime Flow

![RCAnnon v2 Runtime Flow](diagrams/architecture-runtime.svg)

1. **Request (`cURL` or `MCP`):** A caller selects a workflow (`base`, `optimal`, or `mas`) and targets a cluster/namespace.
2. **Collect Evidence:** The Kubernetes Evidence Service gathers manifests, events, logs, metrics (`metrics.k8s.io`), and diagnostic checks read-only, redacts secrets, and stores a snapshot in `SQLite`.
3. **Run Workflow:** If usable evidence exists, the selected `LangGraph` workflow queries the OpenAI-compatible model provider; otherwise it returns `insufficient_evidence`.
4. **Store & Return:** Results are saved in `SQLite` and returned as JSON, SSE, or an MCP tool response.

## Repository Layout (`v2` Reset)

- `src/`: New Architecture v2 application code (`FastAPI` + `FastMCP`, Kubernetes Evidence Service, `LangGraph` workflows, `SQLite` store).
- `prompts/`: Locked versioned system prompts (`base.md`, `optimal.md`, `mas/*.md`).
- `scenarios/`: 16 minimal single-manifest Kubernetes incident scenarios (`01`–`16`) in isolated `rca-NN` namespaces.
- `tests/prompt_checks/`: Self-contained offline prompt and schema validation tests.
- `infrastructure/`: Minimal `kind` lab (`metrics-server` + read-only RBAC) and Docker Compose templates.
