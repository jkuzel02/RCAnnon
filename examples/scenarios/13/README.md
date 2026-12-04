# Scenario 13

**Incident:** The data volume remains unbound and the api workload cannot start.

**Known root cause (`rca.json`):** PersistentVolumeClaim/data explicitly requests nonexistent StorageClass/rca-missing-storage.

## Reproduce in Kind

```sh
kubectl --context kind-local apply -f examples/scenarios/13/manifest/rca-13-namespace.yaml
kubectl --context kind-local apply -f examples/scenarios/13/manifest/
```

## Clean Up

```sh
kubectl --context kind-local delete -f examples/scenarios/13/manifest/
```
