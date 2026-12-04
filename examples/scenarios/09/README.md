# Scenario 09

**Incident:** Service/api requests fail even though its selected backend is ready.

**Known root cause (`rca.json`):** Service/api targetPort is 8080 but the web application listens on port 5678.

## Reproduce in Kind

```sh
kubectl --context kind-local apply -f examples/scenarios/09/manifest/rca-09-namespace.yaml
kubectl --context kind-local apply -f examples/scenarios/09/manifest/
```

## Clean Up

```sh
kubectl --context kind-local delete -f examples/scenarios/09/manifest/
```
