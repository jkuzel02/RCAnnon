# Scenario 08

**Incident:** The api backend responds directly but is unreachable through Service/api.

**Known root cause (`rca.json`):** Service/api selects app=ap1 while the intended backend Pods are labeled app=api.

## Reproduce in Kind

```sh
kubectl --context kind-local apply -f examples/scenarios/08/manifest/rca-08-namespace.yaml
kubectl --context kind-local apply -f examples/scenarios/08/manifest/
```

## Clean Up

```sh
kubectl --context kind-local delete -f examples/scenarios/08/manifest/
```
