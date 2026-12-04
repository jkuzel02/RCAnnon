# Getting Started

RCAnnon is currently transitioning to **Architecture v2** (`src/`): a minimal Docker-first service on port `8000` exposing **FastAPI** at `/api` (for `curl` / HTTP and `tests/benchmarks/`) and **FastMCP** at `/mcp` (Streamable HTTP for AI coding assistants like Antigravity, Codex, Claude Code, OpenCode, and Vibe) with selectable `LangGraph` workflows (`base`, `optimal`, `mas`).

## What Works Today

- **ASGI Server (`rcannon.server:create_app`):**
  - Copy `.env.example` to `.env`, generate a bearer token with `openssl rand -hex 32`, and set `RCANNON_API_TOKEN`, `KUBECONFIG_FILE`, `RCANNON_ALLOWED_NAMESPACES`, and your provider settings (`OPENAI_API_KEY`, optional `OPENAI_BASE_URL` and `OPENAI_MODEL`) in `.env`.
  - Run locally on loopback without proxy header trust:

    ```sh
    uv run --locked --env-file .env uvicorn rcannon.server:create_app --factory --host 127.0.0.1 --port 8000 --no-proxy-headers
    ```

  - Export `RCANNON_API_TOKEN` into your caller environment if needed (do not `source` arbitrary files) and call the REST API:

    ```sh
    curl -H "Authorization: Bearer ${RCANNON_API_TOKEN}" http://127.0.0.1:8000/api/workflows
    curl -X POST -H "Authorization: Bearer ${RCANNON_API_TOKEN}" -H "Content-Type: application/json" \
      -d '{"namespace":"demo","incident":"Pods are failing to start"}' \
      http://127.0.0.1:8000/api/analyze
    ```

  - `PUT /api/workflows/default` updates the process-local default workflow (resets on restart; `POST /api/analyze` also accepts a per-request `workflow` override).
  - **Local MCP (`/mcp`):** Disabled by default (`RCANNON_ENABLE_LOCAL_MCP=false`). Set `RCANNON_ENABLE_LOCAL_MCP=true` only for local loopback runs; remote deployments must keep `RCANNON_ENABLE_LOCAL_MCP=false` and exclude `/mcp` from ingress. Requests from non-loopback clients or untrusted `Host`/`Origin` headers are rejected with `403`. To verify a client, register `http://127.0.0.1:8000/mcp` as Streamable HTTP, call `list_workflows`, and expect `base`, `optimal`, and `mas`.
    - Observed verification: automated FastMCP `Client` over ASGI called all tools (`analyze_incident`, `list_workflows`, `collect_evidence`); live loopback FastMCP `Client` `list_workflows` passed; Codex headless discovered and attempted `list_workflows` (client approval required); Claude Code returned not logged in; OpenCode was unavailable on `PATH`; Antigravity and Mistral Vibe client verification are pending.

- **Minimal Kind lab** with 16 cases in `examples/scenarios/`.

  ```sh
  bash examples/k8s/bootstrap.sh
  kubectl --context kind-local apply -f examples/scenarios/01/manifest/rca01-namespace.yaml
  kubectl --context kind-local apply -f examples/scenarios/01/manifest/
  ```

- **Prompt tests** for Base, Optimal, and MAS call an OpenAI-compatible API directly. See [Testing](testing.md#prompt-tests) for setup and commands.

The [prompts guide](prompts.md) documents the Optimal prompt and the four MAS specialists and Report Synthesizer. See [Architecture v2](architecture.md) for the implemented application workflows.

## Container Deployment and Benchmarks

- See [Container Image and Compose Deployment](container-image.md) for
  `compose.yaml` (default GHCR REST-only), `compose.build.yaml` (local image
  build overlay), and `compose.local-mcp.yaml` (Linux host-network local Kind
  + `/mcp` overlay).
- See [Testing Guide](testing.md) for the opt-in same-snapshot scenario
  benchmark (`tests/benchmarks/runner.py`).
