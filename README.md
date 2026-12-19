<div align="center">

<img src="./docs/figures/rcannon-logo.png" alt="RCAnnon logo" width="140" />

# RCAnnon

[![GHCR Container Image](https://img.shields.io/badge/GHCR-container%20image-2496ED?style=flat-square&logo=docker&logoColor=white)](./docs/container-image.md)
[![Python and uv](https://img.shields.io/badge/Python-uv-3776AB?style=flat-square&logo=python&logoColor=white)](./pyproject.toml)
[![LangGraph Workflows](https://img.shields.io/badge/LangGraph-agentic%20workflows-111827?style=flat-square)](./docs/architecture.md)

</div>

RCAnnon is a service for read-only Kubernetes root cause analysis — run it standalone, with Docker Compose, or directly inside a Kubernetes cluster. Pick any discovered namespace (or restrict access with an optional allowlist) and describe an incident through the **Web UI**, **REST API**, or **Local MCP**; RCAnnon collects redacted cluster evidence and analyzes it with any OpenAI-compatible model.

<div align="center">
  <img src="./docs/figures/web-ui-demo.gif" alt="RCAnnon Web UI dark-mode demo" width="826" />
</div>

## Features

- **Three analysis modes:**
  - **Quick** — low tokens, plain-text report.
  - **Balanced** — medium tokens, structured RCA.
  - **Deep** — high tokens, multi-agent RCA.
- **Visual Kubernetes topology** — health status of each Kubernetes resource along the incident path.
- **Grounded evidence table** — verbatim redacted pod status, events, logs, and manifests.
- **Read-only & private** — optional namespace allowlist, credential redaction, and no Secret reads or pod exec ([how to verify](./SECURITY.md#verifying-read-only-and-no-secret-access)).
- **Web UI, REST API & Local MCP** — run from the browser, `curl`, or local coding agents ([Antigravity](./docs/coding-agents/antigravity.md), [Claude Code](./docs/coding-agents/claude-code.md), [Codex](./docs/coding-agents/codex.md), [Mistral Vibe](./docs/coding-agents/mistral-vibe.md), [OpenCode](./docs/coding-agents/opencode.md)).

## Documentation

- [Getting Started](./docs/getting-started.md) — standalone Python, Docker Compose, and Kubernetes quick start plus local Kind lab setup.
- [User Guide](./docs/user-guide.md) — Web UI walkthrough (all three modes), REST API `curl` examples, and Local MCP setup guides for coding agents.
- [Observability](./docs/observability.md) — export metrics, logs, and traces to the local Docker Compose stack and inspect them in Grafana.
- [Container Image and Compose Deployment](./docs/container-image.md) — `compose.yaml`, local Docker builds, `examples/local-mcp/compose.yaml`, and troubleshooting.
- [Architecture](./docs/architecture.md) — `src/` service design, LangGraph workflows, and runtime flow.
- [Testing](./docs/testing.md) — offline suites, live prompt checks, and opt-in same-snapshot scenario benchmarks.

## Contributing

Contributions are welcome and appreciated! See [Contributing](./CONTRIBUTING.md) for our guidelines.

## License

Licensed under the [Apache License 2.0](./LICENSE).
