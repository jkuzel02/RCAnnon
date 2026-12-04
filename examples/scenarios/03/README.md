# Scenario 03

**Incident:** The api application repeatedly exits during startup after configuration is reloaded.

**Known root cause (`rca.json`):** ConfigMap/settings supplies APP_MODE=unsupported, which the application rejects.

## Reproduce in Kind

```sh
kubectl --context kind-local apply -f examples/scenarios/03/manifest/rca-03-namespace.yaml
kubectl --context kind-local apply -f examples/scenarios/03/manifest/
```

## Clean Up

```sh
kubectl --context kind-local delete -f examples/scenarios/03/manifest/
```
