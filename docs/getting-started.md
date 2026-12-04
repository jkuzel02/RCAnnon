# Getting Started

Release `0.7.1` ships the **backend service only** (`src/`, `rcannon.server:create_app` on port `8000`): a bearer-authenticated **FastAPI** REST API at `/api` and an opt-in local **FastMCP** server at `/mcp` (Streamable HTTP) with selectable `LangGraph` workflows (`base`, `optimal`, `mas`). There is no browser UI yet in `0.7.1`.

## Quick Start (Pinned GHCR `0.7.0`)

1. **Create `.env` from `.env.example`:**
   - Generate a bearer token with `openssl rand -hex 32` and set `RCANNON_API_TOKEN`.
   - Set `OPENAI_API_KEY` (and optional `OPENAI_BASE_URL`, default `https://api.openai.com/v1`, and `OPENAI_MODEL`, default `gpt-4o-mini`).
   - Set `RCANNON_ALLOWED_NAMESPACES` (comma-separated allowlist, for example `demo,rca-01`).
   - Set `KUBECONFIG_FILE` to an **absolute path** to a standalone, read-only kubeconfig file readable by container UID `10001` (for example `chmod 0440` with a matching group or UID ownership). Do not mount `~/.kube` or a Kind admin kubeconfig.

2. **Confirm the resolved image before starting:**

   ```sh
   RCANNON_IMAGE_TAG=0.7.0 docker compose config --images
   ```

   `docker compose config --images` does not print secrets, but Compose still requires your interpolation settings in `.env` (or the shell) to validate the configuration. Stock `compose.yaml` now defaults to `0.7.0` when `RCANNON_IMAGE_TAG` is unset; however, if `.env` sets `RCANNON_IMAGE_TAG=latest`, that overrides the default, so change or remove that setting in `.env` and confirm with `docker compose config --images`. The published `0.7.0` manifest is verified (`latest` is left untouched).

   > [!WARNING]
   > If a container starts a legacy Python 3.12 `/app/rca` image that asks for a UI token, you are running the wrong image. Do **not** set a legacy UI token; switch to `0.7.0`.

3. **Start the backend:**

   ```sh
   RCANNON_IMAGE_TAG=0.7.0 docker compose up -d --pull always
   ```

   For local Linux Docker with a Kind cluster on `127.0.0.1` and loopback MCP enabled:

   ```sh
   RCANNON_IMAGE_TAG=0.7.0 docker compose -f compose.yaml -f compose.local-mcp.yaml up -d --pull always
   ```

## Smoke Verification vs. Full Live Verification

- **Setup and smoke verification (no model inference):**
  1. `RCANNON_IMAGE_TAG=0.7.0 docker compose config --images` confirms `ghcr.io/jkuzel02/rcannon:0.7.0`.
  2. Export `RCANNON_API_TOKEN` in your shell (do not `source` arbitrary files) and verify authenticated health and workflow discovery:

     ```sh
     curl -sf -H "Authorization: Bearer ${RCANNON_API_TOKEN}" http://127.0.0.1:8000/api/health
     curl -sf -H "Authorization: Bearer ${RCANNON_API_TOKEN}" http://127.0.0.1:8000/api/workflows
     ```

- **Full live verification (requires cluster + model provider):**
  Run an analysis against an allowlisted namespace (`demo` or `rca-NN` with read-only RBAC granted to the collector `ServiceAccount`):

  ```sh
  curl -sf -X POST \
    -H "Authorization: Bearer ${RCANNON_API_TOKEN}" \
    -H "Content-Type: application/json" \
    -d '{"namespace":"demo","incident":"Pods are failing to start"}' \
    http://127.0.0.1:8000/api/analyze
  ```

  `base` returns free text in `report`; `optimal` and `mas` return a validated RCA JSON object. See [REST API and Local MCP Reference](api.md) for all methods, output modes, and error codes.

## Local MCP (`/mcp`)

- Disabled by default (`RCANNON_ENABLE_LOCAL_MCP=false`). Remote deployments must keep it disabled and exclude `/mcp` from public ingress.
- When enabled via `compose.local-mcp.yaml` (or local loopback `uvicorn`), `/mcp` listens on `http://127.0.0.1:8000/mcp` (Streamable HTTP) and exposes `list_workflows`, `collect_evidence`, and `analyze_incident`.
- Observed verification: automated FastMCP `Client` over ASGI called all three tools; live loopback `Client` `list_workflows` passed; Codex headless discovered and attempted `list_workflows` (client approval required); Claude Code returned not logged in; OpenCode was unavailable on `PATH`; Antigravity and Mistral Vibe client verification are pending.

## Local Python Development (`uv`)

```sh
uv run --locked --env-file .env uvicorn rcannon.server:create_app --factory --host 127.0.0.1 --port 8000 --no-proxy-headers
```

For the 16-scenario Kind lab (`examples/scenarios/01`–`16`), see [Kind setup](../examples/k8s/README.md), [Container Image and Compose Deployment](container-image.md), [Testing](testing.md), [Prompts](prompts.md), and [Architecture](architecture.md).
