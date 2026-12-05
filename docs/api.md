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
| `502` | Upstream model provider or Kubernetes API failure (`UpstreamError`). When the provider confirms that `OPENAI_MODEL` is invalid or unavailable, the response keeps HTTP `502` and includes `"code": "invalid_model"` alongside an actionable safe `detail` message. Unrelated upstream failures keep `{"detail": "..."}` without a `code` field. |
| `503` | Missing or invalid server configuration (`ConfigurationError`). |

## Browser UI (`/`)

RCAnnon serves a stateless run-and-view browser UI at `GET /` (with package-native assets at `/ui/styles.css` and `/ui/app.js`, and a same-origin strict-JSON submission handler at `POST /ui/analyze`). There is no built-in login or report history in v1.

- `POST /ui/analyze` attaches `Authorization: Bearer <RCANNON_API_TOKEN>` server-side and dispatches in-process to `POST /api/analyze`, keeping `RCANNON_API_TOKEN` out of browser code, responses, and logs.
- When an analysis request fails, the error panel shows a plain-language cause, next step, and collapsed technical details containing only the safe HTTP status and error code (omitting raw provider messages and credentials) while preserving form inputs and the active theme.
- **Local by default:** By default (`RCANNON_ALLOW_REMOTE_UI=false` and `RCANNON_UI_LOOPBACK_PUBLISH=false`), all browser UI routes reject non-loopback clients, non-local `Host` headers, and cross-origin requests with `403` so unauthenticated remote analysis is not possible. Forwarded headers (`X-Forwarded-*`) are never trusted.
- **Loopback-published dedicated Compose network (`RCANNON_UI_LOOPBACK_PUBLISH=true`):** Default `compose.yaml` publishes port `8000` exclusively on host loopback (`127.0.0.1:8000:8000`) over a dedicated Docker Compose bridge network, so the container sees the Docker bridge gateway address as the peer IP. Setting `RCANNON_UI_LOOPBACK_PUBLISH=true` while `RCANNON_ALLOW_REMOTE_UI` remains `false` allows private container bridge transport for the browser UI, while keeping exact loopback `Host` validation, same-origin `Origin` and `Sec-Fetch-Site` checks, no trust in forwarded headers, and unchanged loopback-only enforcement on `/mcp`. This flag is only for a loopback-published dedicated Compose network and must remain `false` for directly exposed deployments; host-networked deployments such as `compose.local-mcp.yaml` receive real loopback peers and keep it `false`.
- **Gateway deployment mode (`RCANNON_ALLOW_REMOTE_UI=true`):** Separately from loopback-published local Compose, serving the browser UI to remote users requires placing RCAnnon behind an authenticating deployment gateway that authenticates remote browser users before forwarding requests to port `8000`, configuring a unique `RCANNON_API_TOKEN`, and explicitly setting `RCANNON_ALLOW_REMOTE_UI=true`. Never enable `RCANNON_ALLOW_REMOTE_UI=true` on a directly exposed or unauthenticated endpoint.

## Local MCP (`/mcp`)

`/mcp` is disabled by default (`RCANNON_ENABLE_LOCAL_MCP=false`, returning `404` even on loopback) and must remain disabled in remote deployments and excluded from public ingress.

When enabled for local loopback deployments (for example via `compose.local-mcp.yaml`), `/mcp` serves stateless Streamable HTTP on `http://127.0.0.1:8000/mcp` and enforces a loopback-only guard (returning `403` for non-loopback client addresses, non-local or missing/duplicate `Host` headers, or untrusted/duplicate `Origin` headers). It exposes three tools:

- `list_workflows` — returns `{"workflows": ["base", "optimal", "mas"], "default": "..."}`.
- `collect_evidence(namespace)` — collects redacted Kubernetes evidence for a namespace in `RCANNON_ALLOWED_NAMESPACES`.
- `analyze_incident(namespace, incident, workflow=None)` — runs `base`, `optimal`, or `mas` RCA for an allowlisted namespace and returns `{"workflow": "...", "report": ...}`.

If your shell sets `HTTP_PROXY` or `HTTPS_PROXY`, include `NO_PROXY=127.0.0.1,localhost,::1` so local MCP clients connect directly to loopback instead of routing `127.0.0.1` through a proxy.

### Client Setup

Point local MCP clients at the Streamable HTTP endpoint `http://127.0.0.1:8000/mcp`:

- **Codex**: `codex mcp add rcannon --url http://127.0.0.1:8000/mcp` (or ephemeral `-c 'mcp_servers.rcannon.url="http://127.0.0.1:8000/mcp"'`).
- **Claude Code**: `claude mcp add --transport http rcannon http://127.0.0.1:8000/mcp` (or ephemeral `--mcp-config <file>` with `{"mcpServers":{"rcannon":{"type":"http","url":"http://127.0.0.1:8000/mcp"}}}` and `--strict-mcp-config`).
- **Antigravity**: `agy mcp add --type http rcannon http://127.0.0.1:8000/mcp` (writes to `~/.gemini/config/mcp_config.json` under `mcpServers.rcannon.url`).
- **Mistral Vibe**: `vibe mcp add rcannon --url http://127.0.0.1:8000/mcp --transport streamable-http` (or workspace `.vibe/config.toml` with `[[mcp_servers]]`, `name = "rcannon"`, `transport = "streamable-http"`, `url = "http://127.0.0.1:8000/mcp"`).
- **OpenCode**: Configure a local Streamable HTTP MCP server pointing to `http://127.0.0.1:8000/mcp`.

### Verification Status and Client Smoke Tests

- **Loopback HTTP protocol and guards (verified offline with synthetic stubs)**: `uv run --locked pytest tests/src/rcannon/test_mcp.py` verifies default-off `404` (`GET`/`POST`/`DELETE`), non-loopback IPv4/IPv6 and untrusted/missing/duplicate `Host` and `Origin` `403` rejections, valid local `Origin` acceptance, denied namespaces, invalid workflows, masked unexpected errors, and live loopback Streamable HTTP calls to `list_workflows`, `collect_evidence`, and `analyze_incident` (`base`, `optimal`, and `mas`).

Client smoke tests attempted `list_workflows` against a disposable synthetic loopback server (`http://127.0.0.1:<port>/mcp`) using ephemeral client settings only (no persistent settings changes, secret access, or package installs):

| Client | Local Version | Observed Result | Exact Blocker / Pending Human Smoke Test |
| --- | --- | --- | --- |
| **Codex** | `codex-cli 0.174.0` | **Observed `list_workflows` call succeeded** (`codex exec --ephemeral --ignore-user-config -s read-only -c mcp_servers.rcannon.url=... -c mcp_servers.rcannon.tools.list_workflows.approval_mode="approve"`). Server logged `MCP tool completed tool=list_workflows default_workflow=optimal`; client returned `{"workflows":["base","optimal","mas"],"default":"optimal"}`. | None. (Non-interactive `codex exec` required explicit tool approval for `list_workflows` and `NO_PROXY=127.0.0.1,localhost,::1`.) |
| **Claude Code** | `2.1.312` | **MCP handshake succeeded; `tools/call` blocked**. With ephemeral `--mcp-config`, `--strict-mcp-config`, and `--no-session-persistence`, debug logs confirmed `MCP server "rcannon": Successfully connected (transport: http)` with `hasTools: true` and `serverVersion: {"name":"rcannon","version":"4.2.6"}`. | Blocked before `tools/call` by missing/unusable upstream model credentials and endpoint in this environment (`[Bootstrap] Skipped: no usable OAuth, WIF, or API key`, `no first-party credential (No API key available)`, `[claude-code:unrecognized_model]` for `deepseek-v4.1-flash`, timed out retrying `/v1/messages`). **Human owner smoke test required** in an authenticated Claude Code session. |
| **Antigravity** | `agy 1.5.25` | **Not executed** in automated session. | Blocked by two constraints: `agy` has no ephemeral `--mcp-config` CLI flag (MCP servers are loaded from `~/.gemini/config/mcp_config.json` or an enabled plugin, and persistent config changes are disallowed here), and recursive `agy` invocation from inside an Antigravity worker session is disallowed. **Human owner smoke test required** in a local Antigravity session after configuring `http://127.0.0.1:8000/mcp`. |
| **OpenCode** | Not installed | **Not executed**. | `opencode` CLI binary is not installed in this environment and automated installation is disallowed. **Human owner smoke test required** on a machine with OpenCode installed. |
| **Mistral Vibe** | `vibe 3.2.1` | **Exited with status `1`** before contacting `/mcp` using ephemeral `.vibe/config.toml` in a temporary workdir. | Blocked by missing Mistral provider credentials (`Error: Missing MISTRAL_API_KEY environment variable for mistral provider` after attempting to read the system keyring). **Human owner smoke test required** with `MISTRAL_API_KEY` or configured keyring credentials. |
