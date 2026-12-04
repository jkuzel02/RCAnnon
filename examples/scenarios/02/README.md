# Scenario 02

**Incident:** Requests to api become slow or time out under the same scheduled request rate while its process stays running.

**Known root cause (`rca.json`):** Deployment/api limits the CPU-bound web container to 50m CPU.

## Reproduce in Kind

```sh
kubectl --context kind-local apply -f examples/scenarios/02/manifest/rca-02-namespace.yaml
kubectl --context kind-local apply -f examples/scenarios/02/manifest/
```

## Clean Up

```sh
kubectl --context kind-local delete -f examples/scenarios/02/manifest/
```
