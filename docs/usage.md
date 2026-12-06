# Using RCAnnon

RCAnnon exposes three interfaces on port `8000`, all backed by the same read-only Kubernetes evidence collector and LangGraph workflows (`base`, `optimal`, and `mas`):

1. [Web UI](#web-ui) — stateless run-and-view web interface at `/`.
2. [REST API](#rest-api) — bearer-authenticated HTTP API under `/api` for scripts and integrations.
3. [Local MCP](#local-mcp) — opt-in loopback Streamable HTTP server under `/mcp` for local coding agents.

For installation, `.env` settings, and standalone Python, Docker Compose, or Kubernetes launch commands, see [Getting Started](getting-started.md) and [Container Image and Compose Deployment](container-image.md).

---

## Web UI

Once RCAnnon is running, open `http://127.0.0.1:8000` in your browser. The web UI is stateless (no login or saved report history) and runs one incident analysis at a time.

### 1. Submit an incident

1. Select a target **Namespace** from the dropdown (limited to namespaces configured in `RCANNON_ALLOWED_NAMESPACES`).
2. Choose a **Workflow**:
   - **Quick (Plain text · Low tokens)** (API/MCP value: `base`) — single-pass plain-text analysis with the lowest token usage.
   - **Balanced (Structured RCA · Medium tokens)** (API/MCP value: `optimal`) — single-pass structured RCA report validated against a JSON schema.
   - **Deep (Multi-Agent RCA · High tokens)** (API/MCP value: `mas`) — parallel Configuration, Networking, Events, and Telemetry specialists synthesized into a validated structured RCA report with the highest token usage.
3. Enter a short **Incident Description** summarizing the symptoms you observe (use `Shift+Enter` to insert a new line).
4. Press `Enter` or click **Run Analysis** to start the analysis.

![RCAnnon Web UI incident form](figures/web-ui-form.png)

### 2. Read the report and rerun if needed

After the analysis finishes, the form collapses into a compact summary bar at the top and the **Root Cause Analysis** report takes the primary reading area:

- **Structured modes (Balanced / `optimal` and Deep / `mas`)** display five sections in reading order: **Cause**, **Causal Chain**, **Supporting Evidence**, **Remediation**, and **Recovery Check**.
- **Quick mode (`base`)** displays the plain-text response directly.
- Click **Edit incident** in the top summary bar to reopen the prefilled form and run another analysis while keeping the last report visible.
- Use the moon/sun button in the top-right corner to toggle between light and dark themes; your choice is stored locally in the browser.

![RCAnnon Web UI structured RCA report in light mode](figures/web-ui-report.png)

![RCAnnon Web UI structured RCA report in dark mode](figures/web-ui-report-dark.png)

### 3. Handling errors in the browser

If a request fails (for example, an invalid `OPENAI_MODEL` or a cluster connectivity issue), RCAnnon keeps your form inputs and shows an **Analysis Error** panel with:

- A plain-language **cause** and **next step**.
- A collapsed **Technical details** disclosure showing only the safe HTTP status and error code (raw provider messages and credentials are never shown in the browser).

### Local and remote browser access

- **Local by default:** You do not enter `RCANNON_API_TOKEN` in the browser. The UI submits same-origin JSON to `POST /ui/analyze`, and the server attaches `Authorization: Bearer <RCANNON_API_TOKEN>` internally so the token stays out of browser code, responses, and logs. Non-loopback requests are rejected with `403` by default.
- **Remote browser access:** To serve `/` to remote users, place RCAnnon behind an authenticating deployment gateway, configure a unique `RCANNON_API_TOKEN`, and set `RCANNON_ALLOW_REMOTE_UI=true`. Never enable `RCANNON_ALLOW_REMOTE_UI=true` on a directly exposed or unauthenticated endpoint.

---

## REST API

All `/api/*` endpoints require a bearer token configured through `RCANNON_API_TOKEN`:

```text
Authorization: Bearer <RCANNON_API_TOKEN>
```

Generate a token with `openssl rand -hex 32` and keep it out of browser code, model requests, logs, and version control. Export it in your shell before running the `curl` examples below:

```sh
export RCANNON_URL="http://127.0.0.1:8000"
export RCANNON_API_TOKEN="<your-token>"
```

### Check service health (`GET /api/health`)

```sh
curl -sS \
  -H "Authorization: Bearer ${RCANNON_API_TOKEN}" \
  "${RCANNON_URL}/api/health"
```

Example response:

```json
{"status": "ok"}
```

### List workflows (`GET /api/workflows`)

```sh
curl -sS \
  -H "Authorization: Bearer ${RCANNON_API_TOKEN}" \
  "${RCANNON_URL}/api/workflows"
```

Example response:

```json
{"workflows": ["base", "optimal", "mas"], "default": "optimal"}
```

### View or update the default workflow (`GET` / `PUT /api/workflows/default`)

Read the current process-local default workflow:

```sh
curl -sS \
  -H "Authorization: Bearer ${RCANNON_API_TOKEN}" \
  "${RCANNON_URL}/api/workflows/default"
```

Change the default workflow (`"base"`, `"optimal"`, or `"mas"`) for subsequent requests that omit `workflow` (resets when the container restarts):

```sh
curl -sS -X PUT \
  -H "Authorization: Bearer ${RCANNON_API_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{"workflow": "mas"}' \
  "${RCANNON_URL}/api/workflows/default"
```

### Run an incident analysis (`POST /api/analyze`)

Send the target `namespace` (must be in `RCANNON_ALLOWED_NAMESPACES`), the `incident` description, and an optional `workflow` (`base`, `optimal`, or `mas`):

```sh
curl -sS -X POST \
  -H "Authorization: Bearer ${RCANNON_API_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "namespace": "demo",
    "incident": "example-api pods keep restarting with CrashLoopBackOff shortly after startup.",
    "workflow": "optimal"
  }' \
  "${RCANNON_URL}/api/analyze"
```

You can also pass an optional UTC `time_window` (`start` and `end` ISO 8601 timestamps with timezone):

```sh
curl -sS -X POST \
  -H "Authorization: Bearer ${RCANNON_API_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "namespace": "demo",
    "incident": "example-api pods keep restarting with CrashLoopBackOff.",
    "workflow": "mas",
    "time_window": {
      "start": "2026-12-05T20:00:00Z",
      "end": "2026-12-05T20:30:00Z"
    }
  }' \
  "${RCANNON_URL}/api/analyze"
```

### Output modes

- `base` (**Quick**, Low tokens): `report` is a plain-text string.
- `optimal` (**Balanced**, Medium tokens): `report` is a validated JSON object with `cause`, `causal_chain`, `supporting_evidence`, `remediation`, and `recovery_check`.
- `mas` (**Deep**, High tokens): `report` has the same validated JSON structure as `optimal`, synthesized from parallel Configuration, Networking, Events, and Telemetry specialists.

### Error responses

| Status | Meaning and action |
| --- | --- |
| `400` | Invalid input (for example, an invalid workflow name or time window). Fix the request payload. |
| `401` | Missing or invalid bearer token. Check `Authorization: Bearer <RCANNON_API_TOKEN>`. |
| `403` | Target namespace is not in `RCANNON_ALLOWED_NAMESPACES`, or a browser/MCP request came from a non-loopback or untrusted `Host`/`Origin`. |
| `415` | Web UI submission without strict `Content-Type: application/json`. |
| `422` | Request body failed schema validation (for example, missing required fields or unknown keys). |
| `502` | Upstream Kubernetes API or model provider failure. When the provider confirms `OPENAI_MODEL` is invalid or unavailable, the response keeps HTTP `502` and includes `"code": "invalid_model"` alongside a safe configuration hint. Unrelated upstream failures return `{"detail": "..."}` without a `code` field. |
| `503` | Missing or invalid server configuration (for example, `RCANNON_API_TOKEN`, `OPENAI_API_KEY`, or kubeconfig not configured). |

---

## Local MCP

RCAnnon includes an opt-in local FastMCP server over Streamable HTTP at `http://127.0.0.1:8000/mcp` so local coding agents can collect redacted Kubernetes evidence and run RCA directly from your terminal or editor.

- **Disabled by default:** `/mcp` returns `404` unless `RCANNON_ENABLE_LOCAL_MCP=true`. Keep `/mcp` disabled in remote deployments and never expose it through public ingress.
- **How to enable locally:**
  - **Standalone Python (`uv`):**

    ```sh
    RCANNON_ENABLE_LOCAL_MCP=true uv run --locked uvicorn rcannon.server:create_app --factory \
      --host 127.0.0.1 --port 8000 --no-proxy-headers
    ```

  - **Docker Compose (Linux):** Launch RCAnnon with the local MCP Compose overlay (see [Container Image and Compose Deployment](container-image.md)):

    ```sh
    RCANNON_UID="$(id -u)" RCANNON_GID="$(id -g)" \
      docker compose -f compose.yaml -f compose.local-mcp.yaml up -d
    ```

- **Proxy note:** If your shell sets `HTTP_PROXY` or `HTTPS_PROXY`, export `NO_PROXY=127.0.0.1,localhost,::1` so your coding agent connects directly to loopback instead of sending `127.0.0.1` through the proxy.

### Available MCP tools

| Tool | Arguments | What it does |
| --- | --- | --- |
| `list_workflows` | *(none)* | Returns available workflows (`base`, `optimal`, `mas`) and the current default. |
| `collect_evidence` | `namespace` | Collects redacted, read-only Kubernetes evidence for an allowlisted namespace. |
| `analyze_incident` | `namespace`, `incident`, optional `workflow` | Runs `base`, `optimal`, or `mas` RCA and returns `{"workflow": "...", "report": ...}`. |

### Coding agent setup guides

Follow the setup guide for your coding agent to connect it to `http://127.0.0.1:8000/mcp`:

1. [Codex](coding-agents/codex.md)
2. [Claude Code](coding-agents/claude-code.md)
3. [Antigravity](coding-agents/antigravity.md)
4. [Mistral Vibe](coding-agents/mistral-vibe.md)
5. [OpenCode](coding-agents/opencode.md)
