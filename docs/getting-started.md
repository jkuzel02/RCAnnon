# Getting Started

RCAnnon runs one **FastAPI** service (`rcannon.server:create_app` on port `8000`) providing the browser UI at `/`, a bearer-authenticated REST API at `/api`, and an opt-in local **FastMCP** server at `/mcp` (Streamable HTTP).

## 1. Create `.env`

Copy `.env.example` without overwriting an existing `.env`:

```sh
[ -e .env ] || cp .env.example .env
```

## 2. Configure `.env`

For real cluster analysis, set these variables in `.env` (or export them in the shell you use for Compose):

- `OPENAI_API_KEY` — OpenAI or OpenAI-compatible provider key (optionally also set `OPENAI_BASE_URL` and `OPENAI_MODEL`).
- `RCANNON_API_TOKEN` — unique bearer token generated with `openssl rand -hex 32`.
- `RCANNON_ALLOWED_NAMESPACES` — explicit comma-separated Kubernetes namespace allowlist (for example `demo`).
- `RCA_KUBECONFIG_FILE` — absolute path to a dedicated `chmod 0600` read-only kubeconfig scoped to those namespaces (see [Standalone Read-Only Kubeconfig](container-image.md#standalone-read-only-kubeconfig) or [Kind setup](../examples/k8s/README.md)).

### Missing Configuration Behavior

If you enter only `OPENAI_API_KEY` and leave `RCA_KUBECONFIG_FILE`, `RCANNON_ALLOWED_NAMESPACES`, or `RCANNON_API_TOKEN` unset, `docker compose up -d` starts the container using Compose's loopback-only local test token (`rcannon-local-test`), an empty namespace allowlist, and no configured kubeconfig. Opening `http://127.0.0.1:8000` confirms container startup and loads the browser UI only—it does not verify `OPENAI_API_KEY`, does not connect to a cluster, and does not generate a demo report. Analysis requests fail with `503` (`RCA_KUBECONFIG_FILE is not configured.`) when kubeconfig is missing, or `403` when a namespace is not in `RCANNON_ALLOWED_NAMESPACES`. You must replace `rcannon-local-test` with a generated `RCANNON_API_TOKEN` before configuring `RCA_KUBECONFIG_FILE`.

## 3. Start and Verify

Start the container and check its status (on Linux, pass `RCANNON_UID="$(id -u)" RCANNON_GID="$(id -g)"` so the non-root container can read a host-owned `chmod 0600` kubeconfig):

```sh
docker compose up -d
docker compose ps
```

Open `http://127.0.0.1:8000` in your browser. Once your read-only kubeconfig, allowed namespaces, and API token are configured, choose an allowlisted namespace and workflow (`base`, `optimal`, or `mas`), enter an incident description, and submit to view the report.

To verify REST liveness (confirms container startup only; does not validate `OPENAI_API_KEY`), use your configured `RCANNON_API_TOKEN` (or `rcannon-local-test` only when testing local startup without a kubeconfig):

```sh
curl -sf -H "Authorization: Bearer ${RCANNON_API_TOKEN:-rcannon-local-test}" http://127.0.0.1:8000/api/health
```

See [REST API and Local MCP Reference](api.md) for all endpoints and error codes, and [Container Image and Compose Deployment](container-image.md) for full configuration, Kind/MCP overlays, and troubleshooting.
