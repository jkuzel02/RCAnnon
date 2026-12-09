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

   ```sh
   docker compose up -d
   ```

   *(On macOS/Windows Docker Desktop, enable **Host networking** in Docker
   Desktop settings so `network_mode: host` binds `127.0.0.1:8000`. To also
   enable loopback `/mcp` for local coding agents, add
   `-f examples/local-mcp/compose.yaml`.)*

3. Open `http://127.0.0.1:8000` in your browser, select namespace `demo`, paste
   one of the example prompts above, pick a workflow (**Quick**, **Balanced**,
   or **Deep**), and click **Run Analysis**.

To send traces, metrics, and logs to a local Grafana stack, set the collector
URL in `compose.yaml` using the [observability guide](observability.md).

### Option 2: Kubernetes (Helm chart)

Install RCAnnon with the chart in `charts/rcannon/`. The chart supports
deploying RCAnnon in a **management cluster** targeting a separate workload
cluster (`targetCluster.mode=kubeconfig`, default) or inside the **same
cluster** it diagnoses (`targetCluster.mode=inCluster`).

1. Create the credentials Secret in the release namespace (generate
   `RCANNON_API_TOKEN` with `openssl rand -hex 32`):

   ```sh
   kubectl create namespace rcannon-system
   kubectl -n rcannon-system create secret generic rcannon-creds \
     --from-literal=OPENAI_API_KEY='<your-provider-api-key>' \
     --from-literal=RCANNON_API_TOKEN="$(openssl rand -hex 32)"
   ```

2. **Separate workload cluster (recommended, `targetCluster.mode=kubeconfig`):**
   - On the **target workload cluster**, issue a dedicated read-only client TLS
     certificate (`CN=rcannon-collector`) via a Kubernetes
     `CertificateSigningRequest` (with `expirationSeconds` or `cert-manager`
     renewal) and bind `User: rcannon-collector` to namespace-scoped read-only
     RBAC matching `examples/k8s/rbac/manifest.yaml` (no `secrets`, no
     `pods/exec`, no write verbs).
   - Package `certificate-authority-data`, `client-certificate-data`, and
     `client-key-data` into a read-only `kubeconfig` file and store it as a
     Secret in the **management cluster**:

     ```sh
     kubectl -n rcannon-system create secret generic rcannon-target-kubeconfig \
       --from-file=kubeconfig=./target-cluster-readonly.kubeconfig
     ```

   - Install the Helm release from GitHub Packages (OCI) in the management
     cluster (RCAnnon reloads the mounted kubeconfig automatically when the
     Secret rotates):

     ```sh
     helm upgrade --install rcannon oci://ghcr.io/jkuzel02/charts/rcannon \
       --namespace rcannon-system \
       --set targetCluster.mode=kubeconfig \
       --set targetCluster.kubeconfig.existingSecret=rcannon-target-kubeconfig \
       --set secrets.existingSecret=rcannon-creds \
       --set 'rcannon.allowedNamespaces={demo}'
     ```

3. **Same-cluster deployment (`targetCluster.mode=inCluster`):**
   Generates a dedicated `ServiceAccount` and namespace-scoped read-only
   `Role`/`RoleBinding` per namespace in `rcannon.allowedNamespaces`:

   ```sh
   helm upgrade --install rcannon oci://ghcr.io/jkuzel02/charts/rcannon \
     --namespace rcannon-system \
     --set targetCluster.mode=inCluster \
     --set secrets.existingSecret=rcannon-creds \
     --set 'rcannon.allowedNamespaces={demo}'
   ```

   To pin a specific release, add `--version <MAJOR.MINOR.PATCH>`. To install
   from a local checkout instead, replace `oci://ghcr.io/jkuzel02/charts/rcannon`
   with `./charts/rcannon`.

The chart hardcodes `RCANNON_ENABLE_LOCAL_MCP=false`, runs non-root with a
read-only root filesystem, and rejects any `Ingress` path exposing `/mcp`.
If serving the Web UI (`/`) remotely, place RCAnnon behind an authenticating
ingress or reverse proxy (v1 has no built-in login).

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
