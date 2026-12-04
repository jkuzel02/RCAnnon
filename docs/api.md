# REST API and Local MCP Reference

Release `0.7.0` exposes a FastAPI REST API under `/api` and an opt-in local FastMCP server under `/mcp` on port `8000`. There is no browser UI in `0.7.0`.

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
| `403` | Namespace not in `RCANNON_ALLOWED_NAMESPACES` (`NamespaceDeniedError`), or non-loopback / untrusted `Host` or `Origin` on `/mcp`. |
| `422` | Request body or schema validation failure (`RequestValidationError`). |
| `502` | Upstream model provider or Kubernetes API failure (`UpstreamError`). |
| `503` | Missing or invalid server configuration (`ConfigurationError`). |

## Local MCP (`/mcp`)

`/mcp` is disabled by default (`RCANNON_ENABLE_LOCAL_MCP=false`) and must remain disabled in remote deployments and excluded from public ingress.

When enabled for local loopback deployments (for example via `compose.local-mcp.yaml`), `/mcp` serves Streamable HTTP on `http://127.0.0.1:8000/mcp` and exposes:

- `list_workflows`
- `collect_evidence`
- `analyze_incident`
