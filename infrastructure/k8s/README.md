# Minimal Kind Lab Cluster

This directory provisions a minimal local Kubernetes cluster (`kind-local`) for testing RCAnnon against real Kubernetes API, events, logs, and metrics (`metrics.k8s.io`).

## Prerequisites

- `docker`
- `kind`
- `kubectl`

## Bootstrap

```sh
bash infrastructure/k8s/bootstrap.sh
```

The script:
1. Creates a bare single-node `kind` cluster (`kind/local.yaml`, no Flux CD, Helm, ingress, or monitoring stack).
2. Applies `metrics-server/kustomization.yaml` so `metrics.k8s.io` is available for pod and node metrics.
3. Applies read-only RBAC (`rbac/rcannon-readonly.yaml`), mints a scoped `rcannon-collector` token, and writes `infrastructure/compose/kubeconfig/config` plus `compose.override.yaml` so Docker Compose reaches `https://local-control-plane:6443`.

## Example Incident Scenario

Apply or inspect the minimal CNI outage example in [scenarios/16/](../../scenarios/16/README.md).

## Cleanup

```sh
kind delete cluster --name local
```
