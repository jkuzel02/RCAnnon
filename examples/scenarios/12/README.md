# Scenario 12

**Incident:** A new api replica stays Pending without being assigned to a node.

**Known root cause (`rca.json`):** Deployment/api requests 1000 CPU cores, exceeding the allocatable CPU on every eligible local test node.

## Reproduce in Kind

```sh
kubectl --context kind-local apply -f examples/scenarios/12/manifest/rca-12-namespace.yaml
kubectl --context kind-local apply -f examples/scenarios/12/manifest/
```

## Clean Up

```sh
kubectl --context kind-local delete -f examples/scenarios/12/manifest/
```
