# Scenario 01

**Incident:** The api workload becomes intermittently unavailable and restarts during its normal bounded memory workload.

**Known root cause (`rca.json`):** Deployment/api sets the web container memory limit to 64Mi although its normal retained allocation is 128 MiB plus interpreter overhead.

## Reproduce in Kind

```sh
kubectl --context kind-local apply -f examples/scenarios/01/manifest/
```

## Clean Up

```sh
kubectl --context kind-local delete -f examples/scenarios/01/manifest/
```
