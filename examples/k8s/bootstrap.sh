#!/usr/bin/env bash
set -euo pipefail
# Resolve paths from this script, regardless of the caller's working directory
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

context="kind-local"

if kind get clusters | grep -Fxq 'local'; then
  printf 'Reusing existing kind cluster local.\n'
else
  kind create cluster --config kind/local.yaml
fi

# Install lightweight metrics-server so metrics.k8s.io works without Flux/Prometheus
kubectl --context "$context" apply -k metrics-server/

# Create the namespaces and apply the read-only RBAC used by RCAnnon
kubectl --context "$context" create namespace rcannon-system --dry-run=client -o yaml | kubectl --context "$context" apply -f -
kubectl --context "$context" create namespace demo --dry-run=client -o yaml | kubectl --context "$context" apply -f -
kubectl --context "$context" apply -f rbac/rcannon-readonly.yaml

printf '\nKind lab ready (bare cluster + metrics-server + read-only RBAC).\n'
printf 'Kubernetes context: %s\n' "$context"
