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
3. Creates the `rcannon-system` and `demo` namespaces and applies read-only RBAC (`rbac/rcannon-readonly.yaml`).

The cluster is then available through the `kind-local` kubectl context.

## Example Incident Scenario

Apply or inspect the minimal CNI outage example in [scenarios/16/](../../scenarios/16/README.md).

## Cleanup

```sh
kind delete cluster --name local
```
