# Scenario 07

**Incident:** The api process runs without restarting, but its Service does not deliver requests to a ready backend.

**Known root cause (`rca.json`):** Deployment/api readinessProbe requests /readyz, which returns 404, instead of the implemented /ready endpoint.

## Reproduce in Kind

```sh
kubectl --context kind-local apply -f examples/scenarios/07/manifest/rca-07-namespace.yaml
kubectl --context kind-local apply -f examples/scenarios/07/manifest/
```

## Clean Up

```sh
kubectl --context kind-local delete -f examples/scenarios/07/manifest/
```
