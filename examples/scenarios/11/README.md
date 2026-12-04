# Scenario 11

**Incident:** The frontend cannot reach its backend despite both applications being ready and DNS working.

**Known root cause (`rca.json`):** NetworkPolicy/frontend-egress isolates app=api Pods but permits only DNS, omitting required backend egress on TCP 8080.

## Reproduce in Kind

```sh
kubectl --context kind-local apply -f examples/scenarios/11/manifest/rca-11-namespace.yaml
kubectl --context kind-local apply -f examples/scenarios/11/manifest/
```

## Clean Up

```sh
kubectl --context kind-local delete -f examples/scenarios/11/manifest/
```
