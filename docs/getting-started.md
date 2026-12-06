# Getting Started

RCAnnon is a pure Python ASGI service (`rcannon.server:create_app`). You can
run it with **Docker Compose**, **directly inside a Kubernetes cluster**, or
**standalone with Python (`uv`)**.

## Quick start (Docker Compose)

1. Copy `.env.example` without overwriting an existing `.env`:

   ```sh
   [ -e .env ] || cp .env.example .env
   ```

2. Set `OPENAI_API_KEY` in `.env`.

3. Start RCAnnon:

   ```sh
   docker compose up -d
   ```

4. Open `http://127.0.0.1:8000` in your browser.

The Web UI opens without a kubeconfig, but running a cluster analysis requires
`RCA_KUBECONFIG_FILE` and `RCANNON_ALLOWED_NAMESPACES`.

If you started RCAnnon for the quick start, stop it before switching to the
Kind setup below:

```sh
docker compose down
```

## Deploy in Kubernetes

Because RCAnnon is a standard ASGI service packaged as
`ghcr.io/jkuzel02/rcannon` (or runnable directly from Python), you can deploy
it inside a Kubernetes cluster as a read-only `Deployment`:

- **Read-only RBAC:** Bind a dedicated `ServiceAccount` to namespace-scoped
  `Role`/`RoleBinding` rules matching `RCANNON_ALLOWED_NAMESPACES` (see
  `examples/k8s/rbac/manifest.yaml` for the minimal read-only verbs; never
  grant `secrets`, `pods/exec`, or write verbs).
- **Credentials & allowlist:** Inject `OPENAI_API_KEY` and a generated
  `RCANNON_API_TOKEN` (`openssl rand -hex 32`) from Kubernetes Secrets, and
  set `RCANNON_ALLOWED_NAMESPACES` to the allowlisted namespaces.
- **Security boundaries:** Keep `RCANNON_ENABLE_LOCAL_MCP=false` (default)
  and never expose `/mcp` through cluster ingress. If you serve the Web UI
  (`/`) to remote users, place RCAnnon behind an authenticating ingress or
  gateway before enabling `RCANNON_ALLOW_REMOTE_UI=true`.

## Quick start (Standalone Python)

Prerequisites: Python `3.14` (pinned in `.python-version`) and
[`uv`](https://docs.astral.sh/uv/).

1. Install dependencies from the lockfile:

   ```sh
   uv sync --locked
   ```

2. Export `OPENAI_API_KEY` and a generated `RCANNON_API_TOKEN` (add
   `RCA_KUBECONFIG_FILE` and `RCANNON_ALLOWED_NAMESPACES` when targeting a
   cluster):

   ```sh
   export OPENAI_API_KEY="<your-api-key>"
   export RCANNON_API_TOKEN="$(openssl rand -hex 32)"
   # Optional for live cluster analysis:
   # export RCA_KUBECONFIG_FILE="$HOME/.kube/rcannon-kind-local.kubeconfig"
   # export RCANNON_ALLOWED_NAMESPACES=demo
   ```

3. Start the ASGI server on loopback:

   ```sh
   uv run --locked uvicorn rcannon.server:create_app --factory \
     --host 127.0.0.1 --port 8000 --no-proxy-headers
   ```

4. Open `http://127.0.0.1:8000` in your browser.

## Run an analysis on local Kind (Linux Docker)

Prerequisites: Docker with Compose (Linux Docker Engine, or running Docker Desktop on macOS/Windows), `kind`, `kubectl`, and a valid `OPENAI_API_KEY` in `.env`. On macOS/Windows with Docker Desktop, `compose.local-mcp.yaml` uses Linux host networking; use `compose.yaml` with a kubeconfig reachable from the container when not running Linux Docker.

1. From the repository root, create the local Kind cluster, metrics-server, namespaces, and read-only RBAC:

   ```sh
   kind create cluster --config examples/k8s/kind/local.yaml
   kubectl --context kind-local apply -k examples/k8s/metrics-server/
   kubectl --context kind-local create namespace rcannon-system
   kubectl --context kind-local create namespace demo
   kubectl --context kind-local apply -f examples/k8s/rbac/manifest.yaml
   ```

2. Create the dedicated read-only kubeconfig at `$HOME/.kube/rcannon-kind-local.kubeconfig` using [Dedicated Read-Only Kubeconfig (`kind-local`)](../examples/k8s/README.md#dedicated-read-only-kubeconfig-kind-local).

3. With `OPENAI_API_KEY` already configured in `.env`, export the cluster settings and run Compose again with the Kind overlay once the kubeconfig is ready, so RCAnnon can reach Kind:

   ```sh
   export RCA_KUBECONFIG_FILE="$HOME/.kube/rcannon-kind-local.kubeconfig"
   export RCANNON_ALLOWED_NAMESPACES=demo
   export RCANNON_API_TOKEN="$(openssl rand -hex 32)"
   RCANNON_UID="$(id -u)" RCANNON_GID="$(id -g)" docker compose -f compose.yaml -f compose.local-mcp.yaml up -d
   ```

4. When ready, create a disposable incident in `demo`:

   ```sh
   kubectl --context kind-local -n demo create deployment example-api --image=busybox:1.36 -- sh -c 'echo "example-api: startup failed" >&2; exit 1'
   ```

5. Open `http://127.0.0.1:8000`, pick `demo`, enter that the example API exits at startup, choose a workflow (**Quick** / `base`, **Balanced** / `optimal`, or **Deep** / `mas`), and submit to view the report. For other cases, see [scenarios](scenarios.md) (each requires namespace-specific RBAC and `RCANNON_ALLOWED_NAMESPACES` access).

## Clean up the lab

```sh
docker compose -f compose.yaml -f compose.local-mcp.yaml down --remove-orphans
kind delete cluster --name local
```

`kind delete cluster --name local` deletes the entire `local` test cluster. Remove only `$HOME/.kube/rcannon-kind-local.kubeconfig` (and `.env` if created for this test), and leave your normal kubeconfig alone.

See [Using RCAnnon](usage.md) for the Web UI walkthrough, REST API `curl` examples, and local MCP coding-agent guides, and [Container Image and Compose Deployment](container-image.md) for full settings, Kind/MCP overlays, and troubleshooting.
