<div align="center">

<img src="./docs/figures/rcannon-logo.png" alt="RCAnnon logo" width="140" />

# RCAnnon

[![GHCR Container Image](https://img.shields.io/badge/GHCR-container%20image-2496ED?style=flat-square&logo=docker&logoColor=white)](./docs/container-image.md)
[![Python and uv](https://img.shields.io/badge/Python-uv-3776AB?style=flat-square&logo=python&logoColor=white)](./pyproject.toml)
[![LangGraph Workflows](https://img.shields.io/badge/LangGraph-agentic%20workflows-111827?style=flat-square)](./docs/architecture.md)
[![License Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-16A34A?style=flat-square)](./LICENSE)

</div>

---

RCAnnon runs read-only Kubernetes root cause analysis from a single Docker Compose service. Describe an incident and pick an allowlisted namespace through the **Browser UI**, **REST API**, or **Local MCP** — RCAnnon collects redacted cluster evidence and analyzes it with any OpenAI-compatible model.

<div align="center">
  <img src="./docs/figures/browser-ui-demo.gif" alt="RCAnnon Browser UI dark-mode demo" width="826" />
</div>

## Highlights

- **Token-aware workflow modes:**
  - **Quick** (`base`) — low tokens, formatted Markdown plain-text analysis.
  - **Balanced** (`optimal`) — medium tokens, schema-validated structured RCA report.
  - **Deep** (`mas`) — high tokens, parallel Configuration, Networking, Events, and Telemetry specialists synthesized into one validated report.
- **Visual Kubernetes Topology Diagram (0 extra LLM tokens):** Balanced and Deep reports open with a deterministic SVG diagram using official Kubernetes resource icons and visual health indicators (`fault`, `warning`, `healthy`).
- **Grounded Supporting Evidence Table (0 extra LLM tokens):** Displays verbatim redacted cluster artifacts (`Pod Status`, `Event`, `Log`, `Manifest`, `Metric`, `Check`) in a scannable 3-column table with expand toggles.
- **Read-only & privacy-safe by design:** Enforces an explicit namespace allowlist, redacts credentials before sending evidence to models or clients, never reads Secrets or executes commands in pods, and protects REST endpoints with `RCANNON_API_TOKEN`.
- **Three interfaces, one service:** Stateless dark/light **Browser UI** (`/`), bearer-authenticated **REST API** (`/api`), and opt-in loopback **Local MCP** (`/mcp`) with setup guides for Codex, Claude Code, Antigravity, Mistral Vibe, and OpenCode.

## Documentation

- [Getting Started](./docs/getting-started.md) — GHCR Compose quick start, `.env`, and dedicated read-only kubeconfig setup.
- [Usage Guide](./docs/usage.md) — Browser UI walkthrough, REST API `curl` examples, and Local MCP setup guides for coding agents.
- [Container Image and Compose Deployment](./docs/container-image.md) — `compose.yaml`, `compose.build.yaml`, `compose.local-mcp.yaml`, and troubleshooting.
- [Architecture](./docs/architecture.md) — `src/` service design, LangGraph workflows, and runtime flow.
- [Testing](./docs/testing.md) — offline suites, live prompt checks, and opt-in same-snapshot scenario benchmarks.

## Contributing

Contributions are welcome and appreciated! See [Contributing](./CONTRIBUTING.md) for our guidelines.

## License

Licensed under the [Apache License 2.0](./LICENSE).
