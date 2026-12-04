# Scenario 16

**Incident:** Newly scheduled Pods in namespace rca-16 remain stuck in ContainerCreating and fail to obtain Pod networking.

**Known root cause (`rca.json`):** The CNI configuration 10-kindnet.conflist references a nonexistent CNI plugin type (nonexistent-cni-plugin), preventing the kubelet CNI runtime from setting up Pod network sandboxes.

> **Note:** To trigger the CNI sandbox failure in `kind-local`, also break `/etc/cni/net.d/10-kindnet.conflist` on `local-control-plane` (back it up first) and restart the Pod.

## Reproduce in Kind

```sh
kubectl --context kind-local apply -f examples/scenarios/16/manifest/rca-16-namespace.yaml
kubectl --context kind-local apply -f examples/scenarios/16/manifest/
```

## Clean Up

```sh
kubectl --context kind-local delete -f examples/scenarios/16/manifest/
```
