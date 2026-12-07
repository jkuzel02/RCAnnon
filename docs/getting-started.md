# Getting Started

RCAnnon is a pure Python ASGI service (`rcannon.server:create_app`) that you
can run with **Docker Compose**, **directly inside a Kubernetes cluster**, or
**standalone with Python (`uv`)**.

Follow the steps below to spin up a local Kind test cluster, deploy a sample
failing Kubernetes manifest, launch RCAnnon, and clean everything up when you
are done.

## 1. Deploy the testing cluster

Prerequisites: Docker with Compose (Linux Docker Engine, or running Docker
Desktop on macOS/Windows), `kind`, `kubectl`, and a valid `OPENAI_API_KEY`.

1. From the repository root, create the local Kind cluster, `metrics-server`,
   namespaces, and read-only RBAC:

   ```sh
   kind create cluster --config examples/k8s/kind/local.yaml
   kubectl --context kind-local apply -k examples/k8s/metrics-server/
   kubectl --context kind-local create namespace rcannon-system
   kubectl --context kind-local create namespace demo
   kubectl --context kind-local apply -f examples/k8s/rbac/manifest.yaml
   ```

2. Create a dedicated read-only kubeconfig at
   `$HOME/.kube/rcannon-kind-local.kubeconfig` using
   [Dedicated Read-Only Kubeconfig (`kind-local`)](../examples/k8s/README.md#dedicated-read-only-kubeconfig-kind-local).

## 2. Deploy test Kubernetes manifests

Deploy one of the three disposable incident manifests in `demo` to test
RCAnnon yourself (remove an example with `kubectl --context kind-local delete -f <file>` before switching to another):

### Example 1: CrashLoopBackOff (`orders-api`)

```sh
kubectl --context kind-local apply -f examples/k8s/incidents/crashloop.yaml
```

- **What breaks:** `orders-api` exits immediately on startup with code `1` and
  enters `CrashLoopBackOff`.
- **Try this prompt:** `orders-api pods in demo keep restarting with CrashLoopBackOff.`

### Example 2: Missing ConfigMap key (`billing-worker`)

```sh
kubectl --context kind-local apply -f examples/k8s/incidents/missing-configmap-key.yaml
```

- **What breaks:** `billing-worker` requires key `BILLING_DB_HOST` from
  `ConfigMap/billing-config` (`optional: false`), causing
  `CreateContainerConfigError`.
- **Try this prompt:** `billing-worker pods in demo are stuck in CreateContainerConfigError and never start.`

### Example 3: Service selector mismatch (`catalog-api`)

```sh
kubectl --context kind-local apply -f examples/k8s/incidents/service-selector-mismatch.yaml
```

- **What breaks:** `Service/catalog-api` selects `tier: frontend`, while the
  running `catalog-api` pods carry `tier: backend`, leaving zero ready
  endpoints.
- **Try this prompt:** `Requests to Service catalog-api in demo fail even though the pods are Running.`

For the full 16-scenario evaluation suite, see [scenarios](scenarios.md) (each
scenario uses its own `rca-NN` namespace and requires matching RBAC).

## 3. Deploy RCAnnon

Choose one of the deployment options below. By default
(`RCANNON_RESTRICT_NAMESPACES=false`), RCAnnon discovers and lists all cluster
namespaces in the Web UI dropdown; set `RCANNON_RESTRICT_NAMESPACES=true` and
`RCANNON_ALLOWED_NAMESPACES=demo` to restrict access to specific namespaces.

### Option 1: Docker Compose

1. Copy `.env.example` without overwriting an existing `.env`, then set
   `OPENAI_API_KEY` (`.env.example` is already pre-filled for the local Kind
   kubeconfig path, and `compose.yaml` defaults to `1000:1000`; set
   `RCANNON_UID` / `RCANNON_GID` only if `id -u` / `id -g` differs on your
   host, and optionally set a generated `RCANNON_API_TOKEN` from
   `openssl rand -hex 32`):

   ```sh
   [ -e .env ] || cp .env.example .env
   ```

2. Start RCAnnon:

   - **Local Kind on Linux Docker** (uses host networking so the container can
     reach Kind on `127.0.0.1` and enables loopback `/mcp`):

     ```sh
     docker compose -f compose.yaml -f examples/local-mcp/compose.yaml up -d
     ```

   - **Standard Compose** (remote cluster reachable over Docker bridge, or
     Docker Desktop on macOS/Windows with a container-reachable kubeconfig;
     `/mcp` stays disabled):

     ```sh
     docker compose up -d
     ```

3. Open `http://127.0.0.1:8000` in your browser, select namespace `demo`, paste
   one of the example prompts above, pick a workflow (**Quick**, **Balanced**,
   or **Deep**), and click **Run Analysis**.

### Option 2: Kubernetes

> [!NOTE]
> An official Helm chart and native in-cluster `ServiceAccount` authentication
> are currently under development (see
> [#201](https://github.com/jkuzel02/RCAnnon/issues/201)). Until then,
> Kubernetes deployment requires a manual `Deployment` with a mounted
> read-only kubeconfig Secret.

Deploy `ghcr.io/jkuzel02/rcannon` as a read-only `Deployment` inside your
cluster:

- Scope read-only RBAC to the target namespaces (see
  `examples/k8s/rbac/manifest.yaml`; never grant `secrets`, `pods/exec`, or
  write verbs) and mount a dedicated read-only kubeconfig Secret at
  `RCANNON_KUBECONFIG_FILE`.
- Inject `OPENAI_API_KEY` and a generated `RCANNON_API_TOKEN`
  (`openssl rand -hex 32`) from Kubernetes Secrets, and keep
  `RCANNON_ENABLE_LOCAL_MCP=false` (never expose `/mcp` via ingress).
- If serving the Web UI (`/`) remotely, place RCAnnon behind an
  authenticating ingress or reverse proxy (v1 has no built-in login).

### Option 3: Standalone Python (`uv`)

Prerequisites: Python `3.14` (pinned in `.python-version`) and
[`uv`](https://docs.astral.sh/uv/).

1. Install dependencies from the lockfile:

   ```sh
   uv sync --locked
   ```

2. Export your provider key, read-only kubeconfig, and a generated bearer
   token:

   ```sh
   export OPENAI_API_KEY="<your-api-key>"
   export RCANNON_KUBECONFIG_FILE="$HOME/.kube/rcannon-kind-local.kubeconfig"
   export RCANNON_API_TOKEN="$(openssl rand -hex 32)"
   ```

3. Start the ASGI server on loopback:

   ```sh
   uv run --locked uvicorn rcannon.server:create_app --factory \
     --host 127.0.0.1 --port 8000 --no-proxy-headers
   ```

4. Open `http://127.0.0.1:8000` in your browser, select namespace `demo`, paste
   one of the example prompts above, pick a workflow (**Quick**, **Balanced**,
   or **Deep**), and click **Run Analysis**.

## 4. Clean up

1. Stop the RCAnnon deployment you used:

   - **Docker Compose (with local-mcp overlay):**

     ```sh
     docker compose -f compose.yaml -f examples/local-mcp/compose.yaml down --remove-orphans
     ```

   - **Docker Compose (standard):**

     ```sh
     docker compose down --remove-orphans
     ```

   - **Standalone Python (`uv`):** press `Ctrl+C` in the terminal running
     `uvicorn`.
   - **Kubernetes:** delete the RCAnnon `Deployment`, `Service`, and Secret in
     your cluster.

2. Delete the local Kind cluster (this also removes all deployed test
   manifests):

   ```sh
   kind delete cluster --name local
   ```

`kind delete cluster --name local` deletes the entire `local` test cluster.
Remove only `$HOME/.kube/rcannon-kind-local.kubeconfig` (and `.env` if created
for this test), and leave your normal kubeconfig alone.

See the [User Guide](user-guide.md) for the Web UI walkthrough, REST API `curl`
examples, and local MCP coding-agent guides, and
[Container Image and Compose Deployment](container-image.md) for full settings,
local builds, Kind/MCP overlays, and troubleshooting.
