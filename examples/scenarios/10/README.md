# Scenario 10

**Incident:** The api frontend returns dependency errors while the catalog backend remains healthy.

**Known root cause (`rca.json`):** Deployment/api uses DEPENDENCY_URL=http://catalogue instead of the existing Service/catalog.

## Reproduce in Kind

```sh
kubectl --context kind-local apply -f examples/scenarios/10/manifest/rca-10-namespace.yaml
kubectl --context kind-local apply -f examples/scenarios/10/manifest/
```

## Clean Up

```sh
kubectl --context kind-local delete -f examples/scenarios/10/manifest/
```
