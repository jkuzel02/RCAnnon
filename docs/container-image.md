# Container Image and Compose Deployment

Container and Docker Compose deployment is one option for running RCAnnon
alongside standalone Python (`uv` + `uvicorn`) and in-cluster Kubernetes
deployment (see [Getting Started](getting-started.md)).

RCAnnon ships a multi-stage `Dockerfile` based on `python:3.14-slim-bookworm`
and pinned `uv` (`0.11.7`). Only the runtime virtual environment is copied into
the final image, and `.dockerignore` uses an allowlist so `.env`, kubeconfig
files, and test fixtures never enter the build context.

RCAnnon ships one **FastAPI** application (`src/`,
`rcannon.server:create_app` on port `8000`): the Web UI at `/`, a
bearer-authenticated REST API at `/api`, and an opt-in local **FastMCP**
server at `/mcp` (Streamable HTTP).

## Configuration Reference

| Variable | Required | Default | Notes |
| --- | --- | --- | --- |
| `OPENAI_API_KEY` | Yes | — | OpenAI or OpenAI-compatible provider key. |
| `RCANNON_API_TOKEN` | No (Compose default: `rcannon-local-test`) | `""` (app) / `rcannon-local-test` (Compose) | Bearer token for `/api`. Replace `rcannon-local-test` with a generated token (`openssl rand -hex 32`) for any non-local or shared deployment. |
| `RCANNON_RESTRICT_NAMESPACES` | No | `false` | When `false`, RCAnnon discovers and lists all cluster namespaces (ignoring `RCANNON_ALLOWED_NAMESPACES`). Set `true` to enforce `RCANNON_ALLOWED_NAMESPACES`. |
| `RCANNON_ALLOWED_NAMESPACES` | No | `""` | Comma-separated namespace allowlist (e.g. `demo,rca-01`), enforced only when `RCANNON_RESTRICT_NAMESPACES=true`. |
| `RCANNON_KUBECONFIG_FILE` | No | Credential-free placeholder | Absolute path to a dedicated `chmod 0600` read-only kubeconfig. |
| `OPENAI_BASE_URL` | No | `https://api.openai.com/v1` | OpenAI-compatible base URL. |
| `OPENAI_MODEL` | No | `gpt-4o-mini` | Model name passed to the provider. |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | No | Empty | OTLP/HTTP collector base URL. Set it under `services.rcannon.environment` in `compose.yaml` to enable [telemetry export](observability.md). |
| `OTEL_EXPORTER_OTLP_HEADERS` | No | Unset | Optional OTLP request headers for collector authentication. |
| `RCANNON_DEFAULT_WORKFLOW` | No | `balanced` | Default workflow (`quick`, `balanced`, or `deep`). |
| `RCANNON_UID` | No | `1000` | Container numeric user ID for reading host-owned `0600` kubeconfigs. |
| `RCANNON_GID` | No | `1000` | Container numeric group ID matching `RCANNON_UID`. |
| `RCANNON_ENABLE_LOCAL_MCP` | No | `false` | Hard-disabled in stock `compose.yaml`; enabled via `examples/local-mcp/compose.yaml` overlay (not an env override in stock Compose). |

## Configuration for Real Analysis

Without `RCANNON_KUBECONFIG_FILE` and a generated `RCANNON_API_TOKEN`,
`docker compose up -d` confirms container startup and loads the UI only—no
cluster evidence is collected, no demo report is generated, and analysis
requests return `503` (`RCANNON_KUBECONFIG_FILE is not configured.`).

To run real cluster analysis:

1. Set `RCANNON_KUBECONFIG_FILE` in `.env` to the **absolute path** of a dedicated, read-only kubeconfig (`chmod 0600`) scoped to your target namespaces (see [Standalone Read-Only Kubeconfig](#standalone-read-only-kubeconfig) or [Kind setup](../examples/k8s/README.md)).
2. Optionally set `RCANNON_RESTRICT_NAMESPACES=true` and `RCANNON_ALLOWED_NAMESPACES` in `.env` to restrict RCAnnon to a comma-separated namespace allowlist (for example `demo,rca-01`); leave `RCANNON_RESTRICT_NAMESPACES=false` (default) to discover and list all cluster namespaces permitted by your Kubernetes RBAC.
3. Optionally export a unique `RCANNON_API_TOKEN` in your current shell (recommended to replace Compose's `rcannon-local-test` default for non-local use). Use the same shell for Compose and `curl`, and optionally store/reuse that token in `.env` across sessions:

   ```sh
   export RCANNON_API_TOKEN="$(openssl rand -hex 32)"
   ```

4. For the default `compose.yaml` deployment, start the container from the same shell so Compose picks up the updated environment (if you launch with overlays such as `examples/local-mcp/compose.yaml` for Kind, rerun the same `docker compose up -d` command with the same `-f` files instead of an unqualified command):

   ```sh
   docker compose up -d
   ```

5. Verify the authenticated health endpoint (`/api/health` confirms service liveness only; it does not validate `OPENAI_API_KEY`):

   ```sh
   curl -sf -H "Authorization: Bearer ${RCANNON_API_TOKEN}" http://127.0.0.1:8000/api/health
   ```

6. Run analysis in the Web UI at `http://127.0.0.1:8000` or send an authenticated `/api/analyze` request:

   ```sh
   curl -sf -X POST \
     -H "Authorization: Bearer ${RCANNON_API_TOKEN}" \
     -H "Content-Type: application/json" \
     -d '{"namespace":"demo","incident":"Pods are failing to start"}' \
     http://127.0.0.1:8000/api/analyze
   ```

## Standalone Read-Only Kubeconfig

- Mount a single standalone kubeconfig file via `RCANNON_KUBECONFIG_FILE` (for
  example, with embedded certificate-authority/client-certificate data and a
  read-only ServiceAccount or user scoped only to your target namespaces). Do
  not mount `~/.kube` and do not use the Kind admin kubeconfig or open file
  permissions.
- Kind bootstrap grants the `demo` namespace only; for scenario namespaces
  (`rca-NN`), grant the same read-only `Role` and `RoleBinding` in the
  selected `rca-NN` namespace to the dedicated collector `ServiceAccount`
  and include that namespace in `RCANNON_ALLOWED_NAMESPACES`. See
  [Kind setup](../examples/k8s/README.md).
- The container runs as non-root (`UID=1000`, `GID=1000` by default in
  `compose.yaml`). If your host user has a different numeric ID on Linux, map
  the container with `RCANNON_UID` and `RCANNON_GID` so a `chmod 0600`
  host-owned kubeconfig remains readable without opening permissions:

  ```sh
  RCANNON_UID="$(id -u)" RCANNON_GID="$(id -g)" docker compose up -d
  ```

- The cluster API server must be reachable from the container's bridge network
  in default `compose.yaml`.

## Default Deployment (`compose.yaml`)

- Pulls the published GHCR image (`ghcr.io/jkuzel02/rcannon:latest`; stock
  `compose.yaml` pulls on startup).
- Exposes REST on host loopback `127.0.0.1:8000` with `--no-proxy-headers`.
- Hard-disables `/mcp` (`RCANNON_ENABLE_LOCAL_MCP=false`). Remote deployments
  must use defaults and never expose `/mcp` on public ingress.
- Mounts `${RCANNON_KUBECONFIG_FILE}` (absolute path) read-only at
  `/etc/rcannon/kubeconfig` with `create_host_path: false`.

```sh
docker compose up -d
```

## Local Build from `Dockerfile`

To build and test the image locally from `Dockerfile` instead of pulling from
GHCR:

```sh
docker build -t rcannon:local .
docker run --rm --env-file .env -p 127.0.0.1:8000:8000 rcannon:local
```

## Local Kind & MCP Overlay (`examples/local-mcp/compose.yaml`, Linux)

For local Linux Docker with a Kind cluster listening on `127.0.0.1` and
loopback `/mcp` enabled, use the host-network overlay:

```sh
RCANNON_UID="$(id -u)" RCANNON_GID="$(id -g)" docker compose -f compose.yaml -f examples/local-mcp/compose.yaml up -d
```

- Uses `network_mode: host` and `ports: !reset []`.
- Binds Uvicorn to `127.0.0.1:8000` with `--no-proxy-headers`.
- Enables `/mcp` only in this local loopback overlay
  (`http://127.0.0.1:8000/mcp`, Streamable HTTP), exposing `list_workflows`,
  `collect_evidence`, and `analyze_incident`.

## Stop

```sh
docker compose down
```

## Local Python Development (`uv`)

Native source runs can use `RCANNON_KUBECONFIG_FILE` directly:

```sh
uv run --locked --env-file .env uvicorn rcannon.server:create_app --factory --host 127.0.0.1 --port 8000 --no-proxy-headers
```

## Application logs

View container logs—including `INFO`-level RCAnnon operational logs and
default Uvicorn runtime and access logs—with:

```sh
docker compose logs rcannon
```

In both the default container image (`Dockerfile`) and the local MCP overlay
(`examples/local-mcp/compose.yaml`), the image sets
`UVICORN_LOG_CONFIG=/app/logging.json` so Uvicorn loads the packaged
`/app/logging.json` (`src/rcannon/logging.json`) configuration via its
`UVICORN` environment variable prefix without passing `--log-config` in `CMD`
or Compose overrides. Both RCAnnon operational logs (`rcannon.*`) and default
Uvicorn runtime and access logs include UTC ISO 8601 timestamps with a trailing
`Z` (for example, `2026-12-05T21:26:10.123Z`). When running locally without
`UVICORN_LOG_CONFIG` or `--log-config`, RCAnnon applies the same UTC ISO 8601
formatter to `rcannon.*` only when no active logging handler is already
configured, preserving custom developer logging setups.

RCAnnon emits standard Python logs under `rcannon.*` for:

- **Service lifecycle:** startup configuration flags (default workflow, local
  MCP status, allowlisted namespace count, kubeconfig configured) and shutdown.
- **REST API outcomes:** default workflow updates, `/api/analyze` completions
  (workflow name and duration), and sanitized failures (`400`, `401`, `403`,
  `422`, `502`, `503`).
- **Local MCP outcomes:** locality guard rejections (`403`) and
  `list_workflows`, `collect_evidence`, and `analyze_incident` completions or
  sanitized failures with durations.
- **Evidence collection:** allowlisted namespace collection completions
  (criteria and record counts, duration) and sanitized Kubernetes read or
  configuration failures.
- **RCA workflow execution:** workflow start, completion (workflow name,
  duration, token-usage status), MAS specialist omissions, and sanitized
  model or workflow failures.

Application logs omit credentials, authorization headers, kubeconfig paths and
contents, prompts, incident descriptions, collected evidence, model output, raw
errors, and tracebacks.

## Troubleshooting

- **Confirm the resolved image before starting:**

  ```sh
  docker compose config --images
  ```

  `docker compose config --images` does not print secrets, but Compose still
  requires your interpolation settings in `.env` (or the shell) to validate the
  configuration. If a container starts a legacy Python 3.12 `/app/rca` image
  asking for a UI token, it is the wrong image—do not set a legacy UI token;
  pull `:latest`.
- **Check container status:** `docker compose ps`
- **Common API errors:** `401` indicates a missing or invalid bearer token
  when `RCANNON_API_TOKEN` is configured, `403` indicates the target namespace
  is not in `RCANNON_ALLOWED_NAMESPACES`, and `502`/`503` indicate unconfigured
  server token (`503`) or cluster/model provider failures. See
  [User Guide](user-guide.md).
- **Check available model IDs (`OPENAI_MODEL` / `invalid_model`):** When
  analysis fails with HTTP `502` and `code: "invalid_model"`, the configured
  `OPENAI_MODEL` was rejected by the provider (for example, a typo such as
  `oss-gpt-120b` instead of `gpt-oss-120b`). Query your provider's
  OpenAI-compatible `/models` endpoint to confirm the exact model IDs available
  to your key, then update `OPENAI_MODEL` in `.env` or your shell environment:

  ```sh
  curl -sf -H "Authorization: Bearer ${OPENAI_API_KEY}" "${OPENAI_BASE_URL}/models"
  ```

- **Reapply Compose configuration after changing `.env` or exported variables:**
  `docker compose restart` restarts the existing container with its original
  environment and does **not** pick up changes to `.env` or exported variables
  such as `OPENAI_MODEL`, `OPENAI_BASE_URL`, `OPENAI_API_KEY`, or
  `RCANNON_ALLOWED_NAMESPACES`. Rerun the same `docker compose up -d` command
  with the same `-f` files used to launch it so Compose recreates the
  container with the updated environment. Do not run an unqualified
  `docker compose up -d` when using overlays—for example, it drops the Kind
  `examples/local-mcp/compose.yaml` overlay. When running with the local Kind & MCP
  overlay, rerun:

  ```sh
  RCANNON_UID="$(id -u)" RCANNON_GID="$(id -g)" docker compose -f compose.yaml -f examples/local-mcp/compose.yaml up -d
  ```
