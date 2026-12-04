# Scenario 15

**Incident:** Users receive HTTP 502 errors from the frontend during repeated backend interruptions.

**Known root cause (`rca.json`):** Deployment/backend limits its web container to 64Mi although the backend retains a bounded 128 MiB allocation plus interpreter overhead.

## Reproduce in Kind

```sh
kubectl --context kind-local apply -f examples/scenarios/15/manifest/rca-15-namespace.yaml
kubectl --context kind-local apply -f examples/scenarios/15/manifest/
```

## Clean Up

```sh
kubectl --context kind-local delete -f examples/scenarios/15/manifest/
```
