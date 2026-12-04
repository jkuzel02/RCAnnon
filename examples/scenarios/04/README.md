# Scenario 04

**Incident:** A new api replica cannot retrieve its container image and never starts its application process.

**Known root cause (`rca.json`):** Deployment/api references python:rca-intentionally-missing-20261109, a nonexistent image tag.

## Reproduce in Kind

```sh
kubectl --context kind-local apply -f examples/scenarios/04/manifest/rca-04-namespace.yaml
kubectl --context kind-local apply -f examples/scenarios/04/manifest/
```

## Clean Up

```sh
kubectl --context kind-local delete -f examples/scenarios/04/manifest/
```
