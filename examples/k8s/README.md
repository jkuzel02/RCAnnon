# Minimal Kind Lab Cluster

This directory provisions a minimal local Kubernetes cluster (`kind-local`) for testing RCAnnon against real Kubernetes API, events, logs, and metrics (`metrics.k8s.io`).

## Prerequisites

- `docker`
- `kind`
- `kubectl`

## Bootstrap

```sh
bash examples/k8s/bootstrap.sh
```

The script:

1. Creates a bare single-node `kind` cluster (`kind/local.yaml`, no Flux CD, Helm, ingress, or monitoring stack).
2. Applies `metrics-server/kustomization.yaml` so `metrics.k8s.io` is available for pod and node metrics.
3. Creates the `rcannon-system` and `demo` namespaces and applies read-only RBAC (`rbac/manifest.yaml`).

The cluster is then available through the `kind-local` kubectl context.

## Dedicated Read-Only Kubeconfig (`kind-local`)

`bootstrap.sh` already creates the `rcannon-system/rcannon-collector` ServiceAccount and binds it to read-only RBAC in the `demo` namespace. To issue a dedicated `chmod 0600` kubeconfig for that ServiceAccount without copying an admin kubeconfig or printing the token:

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

Put the resulting absolute path (`"${HOME}/.kube/rcannon-kind-local.kubeconfig"` expanded) into `RCA_KUBECONFIG_FILE` in `.env`. The ServiceAccount token is short-lived (`--duration=24h`); renew it by removing the file and re-running the commands above when it expires.

## Example Incident Scenario

Apply or inspect the minimal CNI outage example in [scenarios/16/](../scenarios/16/README.md).

## Cleanup

```sh
kind delete cluster --name local
```
