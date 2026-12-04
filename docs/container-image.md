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

- Pulls the published GHCR image (`ghcr.io/jkuzel02/rcannon`; stock `compose.yaml` now defaults to `0.7.0` when `RCANNON_IMAGE_TAG` is unset, as the `0.7.0` manifest is verified while `latest` is left untouched).
- If `.env` sets `RCANNON_IMAGE_TAG=latest`, that overrides the Compose default, so change or remove that setting and confirm the resolved image before starting:

  ```sh
  RCANNON_IMAGE_TAG=0.7.0 docker compose config --images
  ```

  `docker compose config --images` does not print secrets, but Compose still requires your interpolation settings in `.env` (or the shell) to validate the configuration. If a container starts a legacy Python 3.12 `/app/rca` image asking for a UI token, it is the wrong image—do not set a legacy UI token.
- Exposes REST on host loopback `127.0.0.1:8000` with `--no-proxy-headers` (backend only; no browser UI in `0.7.1`).
- Hard-disables `/mcp` (`RCANNON_ENABLE_LOCAL_MCP=false`). Remote deployments must
  use defaults and never expose `/mcp` on public ingress.
- Mounts `${KUBECONFIG_FILE}` (absolute path) read-only at `/etc/rcannon/kubeconfig` with
  `create_host_path: false`.

```sh
RCANNON_IMAGE_TAG=0.7.0 docker compose up -d --pull always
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
RCANNON_IMAGE_TAG=0.7.0 docker compose -f compose.yaml -f compose.local-mcp.yaml up -d --pull always
```

- Uses `network_mode: host` and `ports: !reset []`.
- Binds Uvicorn to `127.0.0.1:8000` with `--no-proxy-headers`.
- Enables `/mcp` only in this local loopback overlay (`http://127.0.0.1:8000/mcp`, Streamable HTTP).
