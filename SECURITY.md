# Security Policy

## Supported Versions

| Version / Branch | Security Updates |
| --- | --- |
| `0.1.x` (latest stable release) | Supported |
| `main` (development branch) | Supported |
| `< 0.1.0` | Unsupported |

## Reporting a Vulnerability

**Please do not report security vulnerabilities in public GitHub issues or pull requests.**

Report suspected vulnerabilities privately through GitHub Security Advisories:

- **Private Advisory Form:** [https://github.com/jkuzel02/RCAnnon/security/advisories/new](https://github.com/jkuzel02/RCAnnon/security/advisories/new)

Include as much context as possible to help maintainers reproduce and triage quickly:

- Affected component, release tag, or commit SHA
- Configuration or deployment topology (Docker Compose vs. management Kubernetes cluster)
- Proof of concept or reproduction steps
- Potential impact (credential exposure, container escape, RBAC escalation, or prompt injection bypass)

Maintainers will acknowledge receipt, assess severity, and coordinate a fix before public disclosure.

## Security & Isolation Model

RCAnnon is built to inspect failing Kubernetes clusters without exposing credentials, mutating cluster state, or tying its own availability to the failing cluster:

- **Read-Only Evidence Collection & Redaction:** The Kubernetes Evidence Service restricts cluster access to read-only `get`/`list` operations (never reading `Secret` values, executing into pods, or mutating resources) and scrubs sensitive values before `SQLite` storage or LLM inference.
- **Minimal Network & Cluster Isolation:** Bind the `/api` and `/mcp` server to loopback (`127.0.0.1:8000`) on local workstations, or place it behind an independently managed TLS reverse proxy for remote access.
- **Deployment Hardening:** Deploy RCAnnon outside the target cluster's failure domain (Docker host or separate management cluster) and grant only the minimum read-only namespace RBAC needed (`examples/k8s/rbac/rcannon-readonly.yaml`).

For deeper contract details, see [docs/architecture.md](./docs/architecture.md) and [docs/container-image.md](./docs/container-image.md).
