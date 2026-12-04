# Scenario 05

**Incident:** The api container cannot start because Kubernetes cannot construct its configured environment.

**Known root cause (`rca.json`):** Secret/credentials exists but lacks the api-token key required by the web container secretKeyRef.

## Reproduce in Kind

```sh
kubectl --context kind-local apply -f examples/scenarios/05/manifest/rca-05-namespace.yaml
kubectl --context kind-local apply -f examples/scenarios/05/manifest/
```

## Clean Up

```sh
kubectl --context kind-local delete -f examples/scenarios/05/manifest/
```
