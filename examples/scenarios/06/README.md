# Scenario 06

**Incident:** The api process is restarted repeatedly before its normal initialization finishes.

**Known root cause (`rca.json`):** Deployment/api has a liveness probe with a short failure budget and no startup probe despite a 40-second initialization.

## Reproduce in Kind

```sh
kubectl --context kind-local apply -f examples/scenarios/06/manifest/rca-06-namespace.yaml
kubectl --context kind-local apply -f examples/scenarios/06/manifest/
```

## Clean Up

```sh
kubectl --context kind-local delete -f examples/scenarios/06/manifest/
```
