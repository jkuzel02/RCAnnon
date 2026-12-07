# Getting Started

RCAnnon is a pure Python ASGI service (`rcannon.server:create_app`) that you
can run with **Docker Compose**, **directly inside a Kubernetes cluster**, or
**standalone with Python (`uv`)**.

## Quick start

Choose one of the deployment options below. The Web UI opens at
`http://127.0.0.1:8000` without a kubeconfig, but running a cluster analysis
requires `RCA_KUBECONFIG_FILE` (or in-cluster RBAC). By default
(`RCANNON_RESTRICT_NAMESPACES=false`), RCAnnon discovers and lists all
cluster namespaces in the dropdown; set `RCANNON_RESTRICT_NAMESPACES=true`
and `RCANNON_ALLOWED_NAMESPACES` to restrict access to specific namespaces.

### Option 1: Docker Compose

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

If you started RCAnnon with Compose for the quick start, stop it before
switching to the Kind setup below:

```sh
docker compose down
```

### Option 2: Kubernetes

> [!NOTE]
> An official Helm chart and native in-cluster `ServiceAccount` authentication
> are currently under development (see
> [#201](https://github.com/jkuzel02/RCAnnon/issues/201)). Until then,
> Kubernetes deployment requires a manual `Deployment` with a mounted
> read-only kubeconfig Secret.

Deploy `ghcr.io/jkuzel02/rcannon` as a read-only `Deployment` inside your
cluster:

- Scope read-only RBAC to the allowlisted namespaces in
  `RCANNON_ALLOWED_NAMESPACES` (see `examples/k8s/rbac/manifest.yaml`; never
  grant `secrets`, `pods/exec`, or write verbs) and mount a dedicated
  read-only kubeconfig Secret at `RCA_KUBECONFIG_FILE`.
- Inject `OPENAI_API_KEY` and a generated `RCANNON_API_TOKEN`
  (`openssl rand -hex 32`) from Kubernetes Secrets, and keep
  `RCANNON_ENABLE_LOCAL_MCP=false` (never expose `/mcp` via ingress).
- If serving the Web UI (`/`) remotely, place RCAnnon behind an
  authenticating ingress or gateway before enabling
  `RCANNON_ALLOW_REMOTE_UI=true`.

### Option 3: Standalone Python (`uv`)

Prerequisites: Python `3.14` (pinned in `.python-version`) and
[`uv`](https://docs.astral.sh/uv/).

1. Install dependencies from the lockfile:

   ```sh
   uv sync --locked
   ```

2. Export `OPENAI_API_KEY` and a generated `RCANNON_API_TOKEN`:

   ```sh
   export OPENAI_API_KEY="<your-api-key>"
   export RCANNON_API_TOKEN="$(openssl rand -hex 32)"
   ```

3. Start the ASGI server on loopback:

   ```sh
   uv run --locked uvicorn rcannon.server:create_app --factory \
     --host 127.0.0.1 --port 8000 --no-proxy-headers
   ```

4. Open `http://127.0.0.1:8000` in your browser.

## Run an analysis on local Kind (Linux Docker)

Prerequisites: Docker with Compose (Linux Docker Engine, or running Docker Desktop on macOS/Windows), `kind`, `kubectl`, and a valid `OPENAI_API_KEY` in `.env`. On macOS/Windows with Docker Desktop, `examples/local-mcp/compose.yaml` uses Linux host networking; use `compose.yaml` with a kubeconfig reachable from the container when not running Linux Docker.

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
   RCANNON_UID="$(id -u)" RCANNON_GID="$(id -g)" docker compose -f compose.yaml -f examples/local-mcp/compose.yaml up -d
   ```

4. When ready, create a disposable incident in `demo`:

   ```sh
   kubectl --context kind-local -n demo create deployment example-api --image=busybox:1.36 -- sh -c 'echo "example-api: startup failed" >&2; exit 1'
   ```

5. Open `http://127.0.0.1:8000`, pick `demo`, enter that the example API exits at startup, choose a workflow (**Quick** / `quick`, **Balanced** / `balanced`, or **Deep** / `deep`), and submit to view the report. For other cases, see [scenarios](scenarios.md) (each requires namespace-specific RBAC and `RCANNON_ALLOWED_NAMESPACES` access).

## Clean up the lab

```sh
docker compose -f compose.yaml -f examples/local-mcp/compose.yaml down --remove-orphans
kind delete cluster --name local
```

`kind delete cluster --name local` deletes the entire `local` test cluster. Remove only `$HOME/.kube/rcannon-kind-local.kubeconfig` (and `.env` if created for this test), and leave your normal kubeconfig alone.

See the [User Guide](user-guide.md) for the Web UI walkthrough, REST API `curl` examples, and local MCP coding-agent guides, and [Container Image and Compose Deployment](container-image.md) for full settings, local builds, Kind/MCP overlays, and troubleshooting.
