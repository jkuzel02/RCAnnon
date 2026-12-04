# Kubernetes RCA Example Cases Scenarios

These 16 scenarios provide incidents for comparing the [Base, Optimal, and MAS approaches](prompts.md). Each case runs in an isolated namespace (`rca-01`–`rca-16`) and stores an incident `context` and a known `root-cause` in `rca.json`. Use the context as model input and reserve the known root cause for evaluation.

## Scenarios

| Case | Namespace | Failure Mode | Manifest |
| --- | --- | --- | --- |
| `01` | `rca-01` | Memory limit below working set (OOMKilled) | [manifest/](../examples/scenarios/01/manifest/) |
| `02` | `rca-02` | CPU throttling under load (`50m` limit) | [manifest/](../examples/scenarios/02/manifest/) |
| `03` | `rca-03` | Invalid `APP_MODE` in `ConfigMap/settings` | [manifest/](../examples/scenarios/03/manifest/) |
| `04` | `rca-04` | Nonexistent container image tag | [manifest/](../examples/scenarios/04/manifest/) |
| `05` | `rca-05` | Missing `api-token` key in `Secret/credentials` | [manifest/](../examples/scenarios/05/manifest/) |
| `06` | `rca-06` | Liveness probe kills slow-starting Pod | [manifest/](../examples/scenarios/06/manifest/) |
| `07` | `rca-07` | Readiness probe requests `/readyz` instead of `/ready` | [manifest/](../examples/scenarios/07/manifest/) |
| `08` | `rca-08` | `Service/api` selector typo (`app=ap1`) | [manifest/](../examples/scenarios/08/manifest/) |
| `09` | `rca-09` | `Service/api` wrong `targetPort` (`8080` vs `5678`) | [manifest/](../examples/scenarios/09/manifest/) |
| `10` | `rca-10` | Wrong dependency DNS name (`http://catalogue`) | [manifest/](../examples/scenarios/10/manifest/) |
| `11` | `rca-11` | `NetworkPolicy/frontend-egress` omits backend TCP `8080` | [manifest/](../examples/scenarios/11/manifest/) |
| `12` | `rca-12` | CPU request (`1000` cores) exceeds node capacity | [manifest/](../examples/scenarios/12/manifest/) |
| `13` | `rca-13` | PVC requests nonexistent `StorageClass` | [manifest/](../examples/scenarios/13/manifest/) |
| `14` | `rca-14` | `Role/config-reader` omits `list` on ConfigMaps | [manifest/](../examples/scenarios/14/manifest/) |
| `15` | `rca-15` | Backend OOM causes frontend HTTP `502` | [manifest/](../examples/scenarios/15/manifest/) |
| `16` | `rca-16` | Misconfigured CNI plugin (`nonexistent-cni-plugin`) | [manifest/](../examples/scenarios/16/manifest/) |

## Usage

Apply the scenario namespace first, then apply the manifest directory:

```sh
kubectl --context kind-local apply -f examples/scenarios/01/manifest/rca01-namespace.yaml
kubectl --context kind-local apply -f examples/scenarios/01/manifest/
```

Each directory (`examples/scenarios/01/`–`examples/scenarios/16/`) contains the following entries:

- `manifest/` — one Kubernetes YAML file per resource, including its isolated `rca-NN` namespace
- `rca.json` — incident `context` and evaluator-only `root-cause`
- `README.md` — short reproduction and cleanup instructions

## Validation

Validate scenario manifests by applying them individually to a disposable
Kubernetes cluster, then remove each scenario namespace before proceeding.
