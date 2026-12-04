# Getting Started

Release `0.7.1` ships the **backend service only** (`src/`, `rcannon.server:create_app` on port `8000`): a bearer-authenticated **FastAPI** REST API at `/api` and an opt-in local **FastMCP** server at `/mcp` (Streamable HTTP) with selectable `LangGraph` workflows (`base`, `optimal`, `mas`). There is no browser UI yet in `0.7.1`.

## 1. Prerequisites

- `docker` and `docker compose`
- `openssl` and `curl`
- `kind` and `kubectl` (if you are using the local Kind lab)

## 2. Create `.env` from `.env.example`

```sh
[ -e .env ] || cp .env.example .env
```

Set the **four required keys** in `.env`:

1. `OPENAI_API_KEY` — your OpenAI or OpenAI-compatible provider key.
2. `RCANNON_API_TOKEN` — generate a bearer token with `openssl rand -hex 32`.
3. `RCANNON_ALLOWED_NAMESPACES` — comma-separated namespace allowlist (for example `demo,rca-01`).
4. `RCA_KUBECONFIG_FILE` — **absolute path** to a dedicated, read-only kubeconfig file (`chmod 0600`). Legacy `KUBECONFIG_FILE` is supported during transition; release `0.7.1` still reads `KUBECONFIG_FILE` internally, while Compose bridges `RCA_KUBECONFIG_FILE` and `KUBECONFIG_FILE` to the container mount.

Optional provider and runtime settings:

- `OPENAI_BASE_URL` (default `https://api.openai.com/v1`)
- `OPENAI_MODEL` (default `gpt-4o-mini`)
- `RCANNON_IMAGE_TAG` (stock `compose.yaml` defaults to `latest` and pulls on startup; verified `latest` at check time is `0.7.1`, and you can optionally pin a known version without a `v` prefix such as `0.7.1`)
- `RCANNON_DEFAULT_WORKFLOW` (default `optimal`)
- `RCANNON_ENABLE_LOCAL_MCP` (default `false`)

## 3. Set Up a Dedicated Read-Only Kubeconfig and RBAC

Do **not** mount `~/.kube` or a Kind admin kubeconfig, and do **not** open file permissions on your kubeconfig. Keep the dedicated kubeconfig at `chmod 0600` and scoped only to `RCANNON_ALLOWED_NAMESPACES` via read-only `Role` / `RoleBinding` rules.

- For a local Kind lab, run `bash examples/k8s/bootstrap.sh` as described in [Kind setup](../examples/k8s/README.md). It creates `kind-local`, installs `metrics-server`, and applies read-only RBAC for the `demo` namespace.
- Issue a dedicated `chmod 0600` kubeconfig for the `rcannon-system/rcannon-collector` ServiceAccount by following [Dedicated Read-Only Kubeconfig (`kind-local`)](../examples/k8s/README.md#dedicated-read-only-kubeconfig-kind-local), then set its absolute path in `RCA_KUBECONFIG_FILE`.
- For scenario namespaces (`rca-NN`), grant the same read-only `Role` and `RoleBinding` in the target namespace and include it in `RCANNON_ALLOWED_NAMESPACES`.

## 4. Start the Backend (and UID Permissions)

Confirm the resolved image before starting:

```sh
docker compose config --images
```

> [!WARNING]
> If a container starts a legacy Python 3.12 `/app/rca` image that asks for a UI token, you are running the wrong image. Do **not** set a legacy UI token; pull `:latest` or pin `RCANNON_IMAGE_TAG=0.7.1`.

By default, the container runs as non-root `10001:10001`. On Linux, if your dedicated `chmod 0600` kubeconfig is owned by your host user, pass `RCANNON_UID` and `RCANNON_GID` so the container runs as your host numeric user:

```sh
RCANNON_UID="$(id -u)" RCANNON_GID="$(id -g)" docker compose up -d
```

For local Linux Docker with a Kind cluster listening on `127.0.0.1` and loopback `/mcp` enabled, use the host-network overlay:

```sh
RCANNON_UID="$(id -u)" RCANNON_GID="$(id -g)" docker compose -f compose.yaml -f compose.local-mcp.yaml up -d
```

Check container status:

```sh
docker compose ps
```

## 5. Setup Smoke vs. Full Live Analysis

- **Setup and smoke verification (no model inference):**
  Export `RCANNON_API_TOKEN` in your shell (do not `source` arbitrary files) and verify authenticated health and workflow discovery:

  ```sh
  curl -sf -H "Authorization: Bearer ${RCANNON_API_TOKEN}" http://127.0.0.1:8000/api/health
  curl -sf -H "Authorization: Bearer ${RCANNON_API_TOKEN}" http://127.0.0.1:8000/api/workflows
  ```

- **Full live analysis (requires cluster + model provider):**
  Run an analysis against an allowlisted namespace (`demo` or `rca-NN`):

  ```sh
  curl -sf -X POST \
    -H "Authorization: Bearer ${RCANNON_API_TOKEN}" \
    -H "Content-Type: application/json" \
    -d '{"namespace":"demo","incident":"Pods are failing to start"}' \
    http://127.0.0.1:8000/api/analyze
  ```

  `base` returns free text in `report`; `optimal` and `mas` return a validated RCA JSON object. Common errors: `401` for a missing or invalid bearer token, `403` if the namespace is not in `RCANNON_ALLOWED_NAMESPACES`, and `502`/`503` for cluster or model provider failures. See [REST API and Local MCP Reference](api.md) for all methods, output modes, and error codes.

## 6. Local MCP (`/mcp`)

- Disabled by default (`RCANNON_ENABLE_LOCAL_MCP=false`). Remote deployments must keep it disabled and exclude `/mcp` from public ingress.
- When enabled via `compose.local-mcp.yaml` (or local loopback `uvicorn`), `/mcp` listens on `http://127.0.0.1:8000/mcp` (Streamable HTTP) and exposes `list_workflows`, `collect_evidence`, and `analyze_incident`.

## 7. Stop

```sh
docker compose down
```

## Local Python Development (`uv`)

Native source runs can use `RCA_KUBECONFIG_FILE` (or `KUBECONFIG_FILE`) directly:

```sh
uv run --locked --env-file .env uvicorn rcannon.server:create_app --factory --host 127.0.0.1 --port 8000 --no-proxy-headers
```

For the 16-scenario Kind lab (`examples/scenarios/01`–`16`), see [Kind setup](../examples/k8s/README.md), [Container Image and Compose Deployment](container-image.md), [Testing](testing.md), [Prompts](prompts.md), and [Architecture](architecture.md).
