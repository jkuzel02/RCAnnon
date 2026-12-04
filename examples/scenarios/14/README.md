# Scenario 14

**Incident:** The controller process runs but fails to list namespace configuration and cannot complete reconciliation.

**Known root cause (`rca.json`):** Role/config-reader permits get but omits list on ConfigMaps for ServiceAccount/controller.

## Reproduce in Kind

```sh
kubectl --context kind-local apply -f examples/scenarios/14/manifest/rca-14-namespace.yaml
kubectl --context kind-local apply -f examples/scenarios/14/manifest/
```

## Clean Up

```sh
kubectl --context kind-local delete -f examples/scenarios/14/manifest/
```
