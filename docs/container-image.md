# Container Image and Compose Deployment

RCAnnon ships a multi-stage `Dockerfile` based on `python:3.14-slim-bookworm`
and pinned `uv` (`0.11.7`). Only the runtime virtual environment is copied into
the final image, and `.dockerignore` uses an allowlist so `.env`, kubeconfig
files, and test fixtures never enter the build context.

## Standalone Read-Only Kubeconfig

- Mount a single standalone kubeconfig file via `RCA_KUBECONFIG_FILE` (legacy
  `KUBECONFIG_FILE` is supported during transition; for example, with embedded
  certificate-authority/client-certificate data and a read-only ServiceAccount
  or user scoped only to `RCANNON_ALLOWED_NAMESPACES`). Do not mount `~/.kube`
  and do not use the Kind admin kubeconfig or open file permissions.
- Kind bootstrap grants the demo namespace only; for scenario namespaces
  (`rca-NN`), grant the same read-only `Role` and `RoleBinding` in the
  selected `rca-NN` namespace to the dedicated collector `ServiceAccount`
  and include that namespace in `RCANNON_ALLOWED_NAMESPACES`.

- The container runs as non-root (`UID=10001`, `GID=10001` by default). On
  Linux, you can map the container to your host non-root numeric user with
  optional `RCANNON_UID` / `RCANNON_GID` so a `chmod 0600` host-owned
  kubeconfig remains readable without opening permissions:

  ```sh
  RCANNON_UID="$(id -u)" RCANNON_GID="$(id -g)" docker compose up -d
  ```
- The cluster API server must be reachable from the container's bridge network
  in default `compose.yaml`.

## Default Deployment (`compose.yaml`)

- Pulls the published GHCR image (`ghcr.io/jkuzel02/rcannon`; stock `compose.yaml` defaults to `latest` via `RCANNON_IMAGE_TAG` and pulls on startup). At check time, verified `latest` is `0.7.1`; you can optionally pin a known version without a `v` prefix (for example `RCANNON_IMAGE_TAG=0.7.1`).
- Confirm the resolved image before starting:

  ```sh
  docker compose config --images
  ```

  `docker compose config --images` does not print secrets, but Compose still requires your interpolation settings in `.env` (or the shell) to validate the configuration. If a container starts a legacy Python 3.12 `/app/rca` image asking for a UI token, it is the wrong image—do not set a legacy UI token; pull `:latest` or pin `RCANNON_IMAGE_TAG=0.7.1`.
- Exposes REST on host loopback `127.0.0.1:8000` with `--no-proxy-headers` (backend only; no browser UI in `0.7.1`).
- Hard-disables `/mcp` (`RCANNON_ENABLE_LOCAL_MCP=false`). Remote deployments must
  use defaults and never expose `/mcp` on public ingress.
- Mounts `${RCA_KUBECONFIG_FILE}` (or legacy `${KUBECONFIG_FILE}`, absolute path) read-only at `/etc/rcannon/kubeconfig` with
  `create_host_path: false`. Release `0.7.1` still reads `KUBECONFIG_FILE` internally, while Compose bridges `RCA_KUBECONFIG_FILE` and `KUBECONFIG_FILE` to the container mount.

```sh
docker compose up -d
```

## Local Build Overlay (`compose.build.yaml`)

To build the image locally from `Dockerfile` instead of pulling from GHCR:

```sh
docker compose -f compose.yaml -f compose.build.yaml build
docker compose -f compose.yaml -f compose.build.yaml up --no-build -d
```

## Local Kind & MCP Overlay (`compose.local-mcp.yaml`, Linux)

For local Linux Docker with a Kind cluster listening on `127.0.0.1`, use the
host-network overlay:

```sh
docker compose -f compose.yaml -f compose.local-mcp.yaml up -d
```

- Uses `network_mode: host` and `ports: !reset []`.
- Binds Uvicorn to `127.0.0.1:8000` with `--no-proxy-headers`.
- Enables `/mcp` only in this local loopback overlay (`http://127.0.0.1:8000/mcp`, Streamable HTTP).
