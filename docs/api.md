# REST API, Browser UI, and Local MCP Reference

RCAnnon exposes a FastAPI REST API under `/api`, a stateless run-and-view browser UI at `/`, and an opt-in local FastMCP server under `/mcp` on port `8000`.

## Authentication

All `/api/*` endpoints require a bearer token configured via `RCANNON_API_TOKEN`:

```text
Authorization: Bearer <RCANNON_API_TOKEN>
```

Generate a token with `openssl rand -hex 32`. Keep `RCANNON_API_TOKEN` out of browser code, model requests, logs, and version control.

## REST Endpoints (`/api`)

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Authenticated liveness check; returns `{"status": "ok"}`. |
| `GET` | `/api/workflows` | Lists available workflows (`workflows`) and the current `default`. |
| `GET` | `/api/workflows/default` | Returns the process-local default workflow (`{"workflow": "..."}`). |
| `PUT` | `/api/workflows/default` | Updates the process-local default workflow (`{"workflow": "base" \| "optimal" \| "mas"}`). Resets on restart. |
| `POST` | `/api/analyze` | Runs RCA for an allowlisted namespace. Accepts `namespace`, `incident`, optional `workflow`, and optional `time_window`. |

### Output Modes

- `base` (Baseline): `report` is free text.
- `optimal` (Optimal): `report` is a validated RCA JSON object (`cause`, `causal_chain`, `supporting_evidence`, `remediation`, `recovery_check`).
- `mas` (Multi-Agent System): `report` is a validated RCA JSON object synthesized from parallel Configuration, Networking, Events, and Telemetry specialists.

### Error Responses

| Status | Cause |
| --- | --- |
| `400` | Invalid input (`InvalidInputError`). |
| `401` | Missing or invalid bearer token (`UnauthorizedError`). |
| `403` | Namespace not in `RCANNON_ALLOWED_NAMESPACES` (`NamespaceDeniedError`), or non-loopback / untrusted `Host` or `Origin` on `/` or `/mcp`. |
| `415` | Browser UI submission without strict `Content-Type: application/json`. |
| `422` | Request body or schema validation failure (`RequestValidationError`). |
| `502` | Upstream model provider or Kubernetes API failure (`UpstreamError`). |
| `503` | Missing or invalid server configuration (`ConfigurationError`). |

## Browser UI (`/`)

RCAnnon serves a stateless run-and-view browser UI at `GET /` (with package-native assets at `/ui/styles.css` and `/ui/app.js`, and a same-origin strict-JSON submission handler at `POST /ui/analyze`). There is no built-in login or report history in v1.

- `POST /ui/analyze` attaches `Authorization: Bearer <RCANNON_API_TOKEN>` server-side and dispatches in-process to `POST /api/analyze`, keeping `RCANNON_API_TOKEN` out of browser code, responses, and logs.
- **Local by default:** By default (`RCANNON_ALLOW_REMOTE_UI=false` and `RCANNON_UI_LOOPBACK_PUBLISH=false`), all browser UI routes reject non-loopback clients, non-local `Host` headers, and cross-origin requests with `403` so unauthenticated remote analysis is not possible. Forwarded headers (`X-Forwarded-*`) are never trusted.
- **Loopback-published dedicated Compose network (`RCANNON_UI_LOOPBACK_PUBLISH=true`):** Default `compose.yaml` publishes port `8000` exclusively on host loopback (`127.0.0.1:8000:8000`) over a dedicated Docker Compose bridge network, so the container sees the Docker bridge gateway address as the peer IP. Setting `RCANNON_UI_LOOPBACK_PUBLISH=true` while `RCANNON_ALLOW_REMOTE_UI` remains `false` allows private container bridge transport for the browser UI, while keeping exact loopback `Host` validation, same-origin `Origin` and `Sec-Fetch-Site` checks, no trust in forwarded headers, and unchanged loopback-only enforcement on `/mcp`. This flag is only for a loopback-published dedicated Compose network and must remain `false` for directly exposed deployments; host-networked deployments such as `compose.local-mcp.yaml` receive real loopback peers and keep it `false`.
- **Gateway deployment mode (`RCANNON_ALLOW_REMOTE_UI=true`):** Separately from loopback-published local Compose, serving the browser UI to remote users requires placing RCAnnon behind an authenticating deployment gateway that authenticates remote browser users before forwarding requests to port `8000`, configuring a unique `RCANNON_API_TOKEN`, and explicitly setting `RCANNON_ALLOW_REMOTE_UI=true`. Never enable `RCANNON_ALLOW_REMOTE_UI=true` on a directly exposed or unauthenticated endpoint.

## Local MCP (`/mcp`)

`/mcp` is disabled by default (`RCANNON_ENABLE_LOCAL_MCP=false`) and must remain disabled in remote deployments and excluded from public ingress.

When enabled for local loopback deployments (for example via `compose.local-mcp.yaml`), `/mcp` serves Streamable HTTP on `http://127.0.0.1:8000/mcp` and exposes:

- `list_workflows`
- `collect_evidence`
- `analyze_incident`
