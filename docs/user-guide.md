# User Guide

RCAnnon exposes three interfaces on port `8000`, all backed by the same read-only Kubernetes evidence collector and LangGraph workflows (`quick`, `balanced`, and `deep`):

1. [Web UI](#web-ui) — stateless dark-mode run-and-view web interface at `/`.
2. [REST API](#rest-api) — bearer-authenticated HTTP API under `/api` for scripts and integrations.
3. [Local MCP](#local-mcp) — opt-in loopback Streamable HTTP server under `/mcp` for local coding agents.

For installation, `.env` settings, and standalone Python, Docker Compose, or Kubernetes launch commands, see [Getting Started](getting-started.md) and [Container Image and Compose Deployment](container-image.md).

---

## Web UI

Once RCAnnon is running, open `http://127.0.0.1:8000` in your browser. The Web UI is stateless (no login or saved report history), dark-mode only, and runs one incident analysis at a time. Clicking the **RCAnnon** logo and title in the top bar opens the RCAnnon GitHub repository.

### 1. Submit an incident

The **Analyze Incident** form contains three controls:

1. **Namespace** — lists all namespaces discovered from the Kubernetes cluster (`default` first, then alphabetical) when `RCANNON_RESTRICT_NAMESPACES=false` (default), or only the namespaces in `RCANNON_ALLOWED_NAMESPACES` when `RCANNON_RESTRICT_NAMESPACES=true`. If `RCANNON_KUBECONFIG_FILE` or `RCANNON_API_TOKEN` is missing (or namespaces cannot be listed), RCAnnon displays a **Configuration Required** banner above the form.
2. **Workflow** — preselected to the server's default (`RCANNON_DEFAULT_WORKFLOW`, defaulting to `balanced` / **Balanced**). Your selection applies to the current analysis run only:
   - **Quick (Plain text)** (API/MCP value: `quick`, Low tokens) — single-pass plain-text Markdown analysis with the lowest token usage.
   - **Balanced (Structured RCA)** (API/MCP value: `balanced`, Medium tokens) — single-pass structured RCA report validated against a JSON schema.
   - **Deep (Multi-Agent RCA)** (API/MCP value: `deep`, High tokens) — parallel Configuration, Networking, Events, and Telemetry specialists synthesized into a validated structured RCA report with the highest token usage.
3. **Incident Description** — auto-sizing free-text summary of the observed symptoms (starts at 3 rows, expands automatically up to ~12 rows as you type or paste more lines, and shrinks back down when text is removed). Press `Enter` to submit or `Shift+Enter` to insert a new line, or click **Run Analysis**. RCAnnon enforces a Kubernetes/workload RCA scope guardrail: unrelated queries, random chatter, or gibberish (such as `"wtf"` or trivia questions) are refused immediately without collecting cluster evidence or calling the model provider.

![RCAnnon Web UI incident form](figures/web-ui-form.png)

### 2. Read the report and rerun if needed

While RCAnnon collects redacted cluster evidence and runs the selected workflow, a compact spinner panel appears below the form. Once the analysis completes, the **Analyze Incident** form stays visible at the top with the same layout, the button changes from **Run Analysis** to **Rerun Analysis**, and the report is appended directly underneath (automatically scrolling into view). Use the **Copy** button in the report header to copy the report as Markdown, or adjust the namespace, workflow, or incident description at any time and click **Rerun Analysis** (or press `Enter`).

#### Mode 1: Quick (`quick`)

**Quick** mode returns a concise Markdown report rendered directly inside the **Root Cause Analysis** panel—ideal for fast triage with minimal token usage.

![RCAnnon Web UI Quick mode report](figures/web-ui-report-quick.png)

#### Mode 2: Balanced (`balanced`)

**Balanced** mode returns a schema-validated structured RCA rendered in reading order:

1. **Root Cause Diagram** — visual Kubernetes resource topology (with bundled Kubernetes resource icons) showing healthy (`green`), warning (`amber`), and faulty (`red`) resources and links along the incident path.
2. **Cause** — highlighted primary root-cause callout.
3. **Causal Chain** — step-by-step progression from the underlying fault to the observed symptom.
4. **Supporting Evidence** — 3-column table (**Type**, **Resource**, **Excerpt**) listing verbatim redacted Kubernetes evidence (Manifests, Pod Status, Events, Logs, Metrics, Checks) with outlined chevron toggle buttons (`Show more` / `Show less`) for long excerpts.
5. **Remediation** — actionable fix steps (with safe Markdown formatting, including inline code, lists, and GFM tables).
6. **Recovery Check** — concrete verification commands and expected post-fix state.

![RCAnnon Web UI Balanced mode structured RCA report](figures/web-ui-report-balanced.png)

#### Mode 3: Deep (`deep`)

**Deep** mode uses the same structured RCA layout as **Balanced**, but runs four specialist agents (**Configuration**, **Networking**, **Events**, and **Telemetry**) in parallel before synthesizing their findings—especially useful for cross-layer or infrastructure incidents such as CNI sandbox failures.

![RCAnnon Web UI Deep mode multi-agent RCA report](figures/web-ui-report-deep.png)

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

### List namespaces (`GET /api/namespaces`)

```sh
curl -sS \
  -H "Authorization: Bearer ${RCANNON_API_TOKEN}" \
  "${RCANNON_URL}/api/namespaces"
```

Example response:

```json
{"namespaces": ["default", "demo"], "restricted": false}
```

### List workflows (`GET /api/workflows`)

```sh
curl -sS \
  -H "Authorization: Bearer ${RCANNON_API_TOKEN}" \
  "${RCANNON_URL}/api/workflows"
```

Example response:

```json
{"workflows": ["quick", "balanced", "deep"], "default": "balanced"}
```

### View or update the default workflow (`GET` / `PUT /api/workflows/default`)

Read the current process-local default workflow:

```sh
curl -sS \
  -H "Authorization: Bearer ${RCANNON_API_TOKEN}" \
  "${RCANNON_URL}/api/workflows/default"
```

Change the default workflow (`"quick"`, `"balanced"`, or `"deep"`) for subsequent requests that omit `workflow` (resets when the container restarts):

```sh
curl -sS -X PUT \
  -H "Authorization: Bearer ${RCANNON_API_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{"workflow": "deep"}' \
  "${RCANNON_URL}/api/workflows/default"
```

### Run an incident analysis (`POST /api/analyze`)

Send the target `namespace`, the `incident` description, and an optional `workflow` (`quick`, `balanced`, or `deep`):

```sh
curl -sS -X POST \
  -H "Authorization: Bearer ${RCANNON_API_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "namespace": "demo",
    "incident": "example-api pods keep restarting with CrashLoopBackOff shortly after startup.",
    "workflow": "balanced"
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
    "workflow": "deep",
    "time_window": {
      "start": "2026-12-05T20:00:00Z",
      "end": "2026-12-05T20:30:00Z"
    }
  }' \
  "${RCANNON_URL}/api/analyze"
```

### Output modes

- `quick` (**Quick**, Low tokens): `report` is a plain-text string.
- `balanced` (**Balanced**, Medium tokens): `report` is a validated JSON object with `cause`, `causal_chain`, `supporting_evidence`, `remediation`, and `recovery_check`.
- `deep` (**Deep**, High tokens): `report` has the same validated JSON structure as `balanced`, synthesized from parallel Configuration, Networking, Events, and Telemetry specialists.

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
  - **Docker Compose (Linux):** Launch RCAnnon with the local MCP Compose overlay (see [Container Image and Compose Deployment](container-image.md)):

    ```sh
    RCANNON_UID="$(id -u)" RCANNON_GID="$(id -g)" \
      docker compose -f compose.yaml -f examples/local-mcp/compose.yaml up -d
    ```

  - **Standalone Python (`uv`):**

    ```sh
    RCANNON_ENABLE_LOCAL_MCP=true uv run --locked uvicorn rcannon.server:create_app --factory \
      --host 127.0.0.1 --port 8000 --no-proxy-headers
    ```

- **Proxy note:** If your shell sets `HTTP_PROXY` or `HTTPS_PROXY`, export `NO_PROXY=127.0.0.1,localhost,::1` so your coding agent connects directly to loopback instead of sending `127.0.0.1` through the proxy.

### Available MCP tools

| Tool | Arguments | What it does |
| --- | --- | --- |
| `list_workflows` | *(none)* | Returns available workflows (`quick`, `balanced`, `deep`) and the current default. |
| `collect_evidence` | `namespace` | Collects redacted, read-only Kubernetes evidence for the target namespace. |
| `analyze_incident` | `namespace`, `incident`, optional `workflow` | Runs `quick`, `balanced`, or `deep` RCA and returns `{"workflow": "...", "report": ...}`. |

### Coding agent setup guides

Follow the setup guide for your coding agent to connect it to `http://127.0.0.1:8000/mcp`:

1. [Codex](coding-agents/codex.md)
2. [Claude Code](coding-agents/claude-code.md)
3. [Antigravity](coding-agents/antigravity.md)
4. [Mistral Vibe](coding-agents/mistral-vibe.md)
5. [OpenCode](coding-agents/opencode.md)
