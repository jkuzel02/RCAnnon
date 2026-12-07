# Minimal Kind Lab Cluster

This directory provisions a minimal local Kubernetes cluster (`kind-local`) for testing RCAnnon against real Kubernetes API, events, logs, and metrics (`metrics.k8s.io`).

## Prerequisites

- `docker`
- `kind`
- `kubectl`

## Create the lab

From the repository root, create the bare single-node `kind` cluster (`examples/k8s/kind/local.yaml`, without Flux CD, Helm, ingress, or a monitoring stack), install `metrics-server`, create the `rcannon-system` and `demo` namespaces, and apply the read-only RBAC manifest:

```sh
kind create cluster --config examples/k8s/kind/local.yaml
kubectl --context kind-local apply -k examples/k8s/metrics-server/
kubectl --context kind-local create namespace rcannon-system
kubectl --context kind-local create namespace demo
kubectl --context kind-local apply -f examples/k8s/rbac/manifest.yaml
```

The cluster is then available through the `kind-local` kubectl context.

## Dedicated Read-Only Kubeconfig (`kind-local`)

The read-only RBAC manifest (`examples/k8s/rbac/manifest.yaml`) creates the `rcannon-system/rcannon-collector` ServiceAccount, grants read-only `get`/`list` on cluster `namespaces` (so RCAnnon discovers `default`, `demo`, `kube-system`, etc. in the dropdown when `RCANNON_RESTRICT_NAMESPACES=false`), and binds it to read-only workload/event/log RBAC in the `demo` namespace. To issue a dedicated `chmod 0600` kubeconfig for that ServiceAccount without copying an admin kubeconfig or printing the token:

```sh
KUBECONFIG_OUT="${HOME}/.kube/rcannon-kind-local.kubeconfig"
if [ -e "${KUBECONFIG_OUT}" ]; then
  echo "Refusing to overwrite existing ${KUBECONFIG_OUT}" >&2
  exit 1
fi
install -m 0600 /dev/null "${KUBECONFIG_OUT}"

CONTEXT="kind-local"
CLUSTER_NAME="$(kubectl config view --raw -o jsonpath="{.contexts[?(@.name==\"${CONTEXT}\")].context.cluster}")"
SERVER="$(kubectl config view --raw -o jsonpath="{.clusters[?(@.name==\"${CLUSTER_NAME}\")].cluster.server}")"
CA_DATA="$(kubectl config view --raw -o jsonpath="{.clusters[?(@.name==\"${CLUSTER_NAME}\")].cluster.certificate-authority-data}")"
TOKEN="$(kubectl --context "${CONTEXT}" -n rcannon-system create token rcannon-collector --duration=24h)"

kubectl --kubeconfig "${KUBECONFIG_OUT}" config set-cluster "${CLUSTER_NAME}" --server="${SERVER}"
kubectl --kubeconfig "${KUBECONFIG_OUT}" config set "clusters.${CLUSTER_NAME}.certificate-authority-data" "${CA_DATA}"
kubectl --kubeconfig "${KUBECONFIG_OUT}" config set-credentials rcannon-collector --token="${TOKEN}"
kubectl --kubeconfig "${KUBECONFIG_OUT}" config set-context "${CONTEXT}" --cluster="${CLUSTER_NAME}" --user=rcannon-collector --namespace=demo
kubectl --kubeconfig "${KUBECONFIG_OUT}" config use-context "${CONTEXT}"
chmod 0600 "${KUBECONFIG_OUT}"

kubectl --kubeconfig "${KUBECONFIG_OUT}" auth can-i list pods -n demo
```

Put the resulting absolute path (`"${HOME}/.kube/rcannon-kind-local.kubeconfig"` expanded) into `RCANNON_KUBECONFIG_FILE` in `.env`.

> [!NOTE]
> The ServiceAccount token is short-lived (`--duration=24h`), and recreating the `kind-local` cluster changes both its loopback API port and CA certificate. Whenever the token expires (`HTTP 401`) or you recreate the cluster (`connection refused` / `MaxRetryError`), remove `${HOME}/.kube/rcannon-kind-local.kubeconfig`, re-run the commands above, and recreate the Compose container (`docker compose -f compose.yaml -f examples/local-mcp/compose.yaml down` followed by `up -d`) so Docker mounts the new file inode instead of the deleted one.

## Example Incident Scenario

Apply or inspect the minimal CNI outage example in [scenarios/16/](../scenarios/16/README.md).

## Cleanup

```sh
kind delete cluster --name local
```
