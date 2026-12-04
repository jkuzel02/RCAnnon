# Container Image and Compose Deployment

RCAnnon ships a multi-stage `Dockerfile` based on `python:3.14-slim-bookworm`
and pinned `uv` (`0.11.7`). Only the runtime virtual environment is copied into
the final image, and `.dockerignore` uses an allowlist so `.env`, kubeconfig
files, and test fixtures never enter the build context.

## Standalone Read-Only Kubeconfig

- Mount a single standalone kubeconfig file via `KUBECONFIG_FILE` (for example,
  with embedded certificate-authority/client-certificate data and a read-only
  ServiceAccount or user scoped only to `RCANNON_ALLOWED_NAMESPACES`). Do not
  mount `~/.kube` and do not use the Kind admin kubeconfig.
- Kind bootstrap grants the demo namespace only; for scenario namespaces
  (`rca-NN`), grant the same read-only `Role` and `RoleBinding` in the
  selected `rca-NN` namespace to the dedicated collector `ServiceAccount`
  and include that namespace in `RCANNON_ALLOWED_NAMESPACES`.

- The container runs as non-root (`UID=10001`, `GID=10001` by default,
  configurable at build time via `RCANNON_UID` / `RCANNON_GID`).
- Ensure the kubeconfig file is readable by the container UID (for example,
  match host/build UID ownership or use a restricted group with `chmod 0440`).
- The cluster API server must be reachable from the container's bridge network
  in default `compose.yaml`.

## Default Deployment (`compose.yaml`)

- Pulls the published GHCR image (`ghcr.io/jkuzel02/rcannon`, override tag via `RCANNON_IMAGE_TAG`).
- Exposes REST on host loopback `127.0.0.1:8000` with `--no-proxy-headers`.
- Hard-disables `/mcp` (`RCANNON_ENABLE_LOCAL_MCP=false`). Remote deployments must
  use defaults and never expose `/mcp` on public ingress.
- Mounts `${KUBECONFIG_FILE}` read-only at `/etc/rcannon/kubeconfig` with
  `create_host_path: false`.

```sh
docker compose -f compose.yaml up
```

## Local Build Overlay (`compose.build.yaml`)

To build the image locally from `Dockerfile` instead of pulling from GHCR:

```sh
docker compose -f compose.yaml -f compose.build.yaml up --build
```

## Local Kind & MCP Overlay (`compose.local-mcp.yaml`, Linux)

For local Linux Docker with a Kind cluster listening on `127.0.0.1`, use the
host-network overlay:

```sh
docker compose -f compose.yaml -f compose.local-mcp.yaml up
```

- Uses `network_mode: host` and `ports: !reset []`.
- Binds Uvicorn to `127.0.0.1:8000` with `--no-proxy-headers`.
- Enables `/mcp` only in this local loopback overlay.
