# Kubernetes RCA Example Cases

These 16 scenarios support the experiment in the project proposal: run an incident in an isolated namespace (`rca-01`–`rca-16`), capture cluster context (manifests, events, logs, metrics, checks), and compare the `base`, `optimal`, and `mas` approaches against the known root cause in `rca.json`.

## Scenarios

| Case | Namespace | Failure Mode | Manifest |
| --- | --- | --- | --- |
| `01` | `rca-01` | Memory limit below working set (OOMKilled) | [manifest.yaml](../scenarios/01/manifest.yaml) |
| `02` | `rca-02` | CPU throttling under load (`50m` limit) | [manifest.yaml](../scenarios/02/manifest.yaml) |
| `03` | `rca-03` | Invalid `APP_MODE` in `ConfigMap/settings` | [manifest.yaml](../scenarios/03/manifest.yaml) |
| `04` | `rca-04` | Nonexistent container image tag | [manifest.yaml](../scenarios/04/manifest.yaml) |
| `05` | `rca-05` | Missing `api-token` key in `Secret/credentials` | [manifest.yaml](../scenarios/05/manifest.yaml) |
| `06` | `rca-06` | Liveness probe kills slow-starting Pod | [manifest.yaml](../scenarios/06/manifest.yaml) |
| `07` | `rca-07` | Readiness probe requests `/readyz` instead of `/ready` | [manifest.yaml](../scenarios/07/manifest.yaml) |
| `08` | `rca-08` | `Service/api` selector typo (`app=ap1`) | [manifest.yaml](../scenarios/08/manifest.yaml) |
| `09` | `rca-09` | `Service/api` wrong `targetPort` (`8080` vs `5678`) | [manifest.yaml](../scenarios/09/manifest.yaml) |
| `10` | `rca-10` | Wrong dependency DNS name (`http://catalogue`) | [manifest.yaml](../scenarios/10/manifest.yaml) |
| `11` | `rca-11` | `NetworkPolicy/frontend-egress` omits backend TCP `8080` | [manifest.yaml](../scenarios/11/manifest.yaml) |
| `12` | `rca-12` | CPU request (`1000` cores) exceeds node capacity | [manifest.yaml](../scenarios/12/manifest.yaml) |
| `13` | `rca-13` | PVC requests nonexistent `StorageClass` | [manifest.yaml](../scenarios/13/manifest.yaml) |
| `14` | `rca-14` | `Role/config-reader` omits `list` on ConfigMaps | [manifest.yaml](../scenarios/14/manifest.yaml) |
| `15` | `rca-15` | Backend OOM causes frontend HTTP `502` | [manifest.yaml](../scenarios/15/manifest.yaml) |
| `16` | `rca-16` | Misconfigured CNI plugin (`nonexistent-cni-plugin`) | [manifest.yaml](../scenarios/16/manifest.yaml) |

## Usage

Apply any scenario directly without Kustomize:

```sh
kubectl --context kind-local apply -f scenarios/01/manifest.yaml
```

Each directory (`scenarios/01/`–`scenarios/16/`) contains only three files:
- `manifest.yaml` — single plain Kubernetes manifest in its isolated `rca-NN` namespace
- `rca.json` — incident `context` and evaluator-only `root-cause`
- `README.md` — short reproduction and cleanup instructions
