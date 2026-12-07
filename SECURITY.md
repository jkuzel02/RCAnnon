# Security Policy

## Reporting a Vulnerability

Please **do not** report security vulnerabilities through public GitHub issues.

Instead, report them privately using **GitHub Security Advisories** (**Security -> Advisories -> Report a vulnerability** in this repository). Include:

- Affected component, version, or commit SHA
- Reproduction steps or proof of concept
- Expected impact and any suggested mitigation

---

## Security Model

RCAnnon is designed as a **read-only** Kubernetes root cause analysis service with defense in depth across Kubernetes RBAC, collector redaction, API authentication, and network boundaries.

### 1. Read-Only Kubernetes Access (No Secret Reads or Pod Exec)

All Kubernetes reads go through a single shared collector ([`src/rcannon/evidence/__init__.py`](./src/rcannon/evidence/__init__.py)) and namespace discovery helper ([`src/rcannon/service.py`](./src/rcannon/service.py)).

The only Kubernetes API operations RCAnnon invokes are:

| API Call | Resource | Purpose |
| --- | --- | --- |
| `core_api.list_namespace` | `namespaces` | Discover available namespaces for the UI/API selector (skipped when `RCANNON_RESTRICT_NAMESPACES=true`) |
| `core_api.list_namespaced_pod` | `pods` | Pod manifests, container status, and topology extraction |
| `core_api.list_namespaced_config_map` | `configmaps` | ConfigMap metadata and key names (`data` and `binaryData` values are replaced with `[REDACTED]`) |
| `core_api.list_namespaced_service` | `services` | Service selectors and port definitions |
| `core_api.list_namespaced_event` | `events` | Namespace warning and normal events |
| `core_api.read_namespaced_pod_log` | `pods/log` | Tailed container logs (`tail_lines=100`, `limit_bytes=8192`) |
| `custom_api.list_namespaced_custom_object` | `metrics.k8s.io/v1beta1` `pods` | Optional pod CPU/memory metrics (gracefully skipped on HTTP 404) |

RCAnnon **never** calls Secret APIs (`list_namespaced_secret`, `read_namespaced_secret`), pod execution/attach/proxy endpoints (`pods/exec`, `pods/attach`, `pods/proxy`, `nodes/proxy`), or any mutating Kubernetes verb (`create`, `patch`, `update`, `delete`).

> **Note on topology references:** [`src/rcannon/topology.py`](./src/rcannon/topology.py) inspects Pod spec references such as `secretRef`, `secretKeyRef`, and `volumes[].secret.secretName` to show which Secret a Pod references in the diagram. It only reads the Secret's **name** from the Pod spec and never fetches the Secret object or its values.

### Verifying Read-Only and No-Secret Access

The checks below are **quick, non-exhaustive sanity checks** you can run in seconds to verify that RCAnnon cannot read Secrets or mutate your cluster. For production environments, **cluster-side Kubernetes RBAC** is the authoritative enforcement boundary.

1. **Verify cluster-enforced RBAC permissions** (authoritative boundary):

   Apply the least-privilege RBAC manifest in [`examples/k8s/rbac/manifest.yaml`](./examples/k8s/rbac/manifest.yaml) and verify that Kubernetes itself denies Secret reads, pod exec, and writes for the collector ServiceAccount:

   ```bash
   SA="system:serviceaccount:rcannon-system:rcannon-collector"
   NS="demo"

   kubectl auth can-i --as="$SA" get secrets -n "$NS"          # expected: no
   kubectl auth can-i --as="$SA" list secrets -n "$NS"         # expected: no
   kubectl auth can-i --as="$SA" create pods/exec -n "$NS"     # expected: no
   kubectl auth can-i --as="$SA" delete pods -n "$NS"          # expected: no
   kubectl auth can-i --as="$SA" patch deployments -n "$NS"    # expected: no
   ```

2. **Quick static check of the Python source:**

   ```bash
   grep -rnE --include='*.py' \
     "secret|pod_exec|connect_get_namespaced_pod_exec|create_namespaced|delete_namespaced|patch_namespaced|replace_namespaced" \
     src/rcannon/
   ```

   Expected result: zero Kubernetes Secret API calls, zero `pod_exec` calls, and zero mutating `create`/`delete`/`patch`/`replace` API calls. Matches only appear in redaction patterns (`src/rcannon/evidence/__init__.py`), Pod spec metadata reference names (`src/rcannon/topology.py`), UI icon mappings (`src/rcannon/ui/__init__.py`), prompt guardrail keywords (`src/rcannon/service.py`), and error-handling comments (`src/rcannon/workflows/openai_client.py`).

3. **Run the automated offline security & access-control tests:**

   ```bash
   uv run --locked pytest \
     tests/src/rcannon/evidence/test_service.py \
     tests/src/rcannon/test_server.py \
     tests/src/rcannon/test_mcp.py \
     tests/src/rcannon/test_guardrails.py
   ```

   These suites test credential redaction, namespace allowlist enforcement, missing/invalid Bearer token rejection, loopback/remote UI boundaries, remote `/mcp` restrictions, and non-Kubernetes prompt rejection.

---

### 2. Credential and Secret Redaction

Before collected evidence is returned to any caller (REST API, Web UI, Local MCP) or sent to an LLM provider, [`src/rcannon/evidence/__init__.py`](./src/rcannon/evidence/__init__.py) recursively redacts sensitive values to `[REDACTED]`:

- **ConfigMap payloads:** All values under `data`, `binaryData`, and `binary_data` are replaced with `[REDACTED]` while preserving key names so missing-key issues remain diagnosable.
- **Pod specs:** Inline `env[].value` entries, all `annotations` values, and values passed to sensitive CLI flags in `command` / `args` are replaced with `[REDACTED]`.
- **Logs, events, and free-text fields:**
  - PEM private key blocks (`-----BEGIN ... PRIVATE KEY-----`)
  - HTTP `Authorization`, `Cookie`, and `Set-Cookie` headers
  - `Bearer <token>` values
  - URL credentials (`scheme://user:pass@host`)
  - Key/value assignments matching credential keys (`password`, `passwd`, `token`, `api_key`, `secret`, `authorization`, `cookie`, `privatekey`, `secretaccesskey`)
- **Error scrubbing:** Kubernetes API failures raise `EvidenceReadError` containing only the HTTP status code or a generic failure message — raw API response bodies are never forwarded to clients or models.

---

### 3. Authentication and Network Boundaries

- **REST API (`POST /api/analyze`, `GET /api/namespaces`, `GET /api/workflows`):**
  - Protected by `Authorization: Bearer <token>` configured via `RCANNON_API_TOKEN`.
  - Generate a strong token with `openssl rand -hex 32`.
  - RCAnnon refuses to start with the test placeholder `rcannon-local-test` whenever `RCANNON_KUBECONFIG_FILE` or `RCANNON_ALLOW_REMOTE_UI=true` is configured ([`src/rcannon/config.py`](./src/rcannon/config.py)).
- **Web UI (`/` and `/ui/analyze`):**
  - Restricted to loopback peers by default (`RCANNON_ALLOW_REMOTE_UI=false`).
  - The Web UI server attaches `RCANNON_API_TOKEN` server-side when calling the internal analysis API — the token is never exposed to browser JavaScript, model requests, or application logs.
  - v1 is stateless and has no built-in user login. For remote browser access, place an authenticating reverse proxy or identity-aware gateway in front of RCAnnon and explicitly opt in with `RCANNON_ALLOW_REMOTE_UI=true`.
- **Local MCP (`/mcp`):**
  - Disabled by default (`RCANNON_ENABLE_LOCAL_MCP=false`).
  - Intended **only** for local loopback Streamable HTTP use (`127.0.0.1`). Keep it disabled in remote deployments and exclude `/mcp` from any public or remote ingress.
- **Namespace Scoping:**
  - Set `RCANNON_RESTRICT_NAMESPACES=true` and `RCANNON_ALLOWED_NAMESPACES=ns1,ns2` to enforce an explicit namespace allowlist at the application layer in addition to Kubernetes RBAC.
- **Incident Scope Guardrail:**
  - Non-Kubernetes, unrelated, or gibberish incident descriptions are rejected before Kubernetes reads or LLM requests are made ([`src/rcannon/service.py`](./src/rcannon/service.py)).

---

### 4. Data Sent to External LLM Providers

When configured with an external `OPENAI_BASE_URL`, RCAnnon sends the following data to that endpoint during an analysis request:

- The user-submitted incident description and selected namespace
- Redacted Kubernetes evidence from the selected namespace (Pod/Service/ConfigMap manifests with values redacted, namespace events, tailed container logs up to 100 lines / 8 KiB per container, and pod metrics)

Redaction reduces accidental credential leakage, but **redaction is regex- and key-based and cannot guarantee catching arbitrary custom secrets** printed in application logs. For sensitive or regulated clusters, point `OPENAI_BASE_URL` to a self-hosted or organization-approved OpenAI-compatible inference endpoint.

---

### 5. Operational Hardening Checklist

- **Use least-privilege RBAC:** Bind RCAnnon to a dedicated read-only ServiceAccount based on [`examples/k8s/rbac/manifest.yaml`](./examples/k8s/rbac/manifest.yaml) — never reuse `cluster-admin` kubeconfigs.
- **Mount kubeconfigs read-only:** Mount `/etc/rcannon/kubeconfig` with `:ro` in Docker Compose and Kubernetes manifests.
- **Rotate short-lived credentials:** Use short-lived ServiceAccount tokens (or bound projected tokens in-cluster) and rotate `RCANNON_API_TOKEN` periodically.
- **Keep secrets out of Git:** Never commit `.env` files, API tokens, or kubeconfig files.
- **Container runtime:** The published container image ([`Dockerfile`](./Dockerfile)) runs as non-root user `rcannon` (`UID 10001`, `GID 10001`) with `uvicorn --no-proxy-headers` and `RCANNON_ENABLE_LOCAL_MCP=false` by default.
