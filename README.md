<div align="center">

<img src="./docs/figures/rcannon-logo.png" alt="RCAnnon logo" width="140" />

# RCAnnon

[![GHCR Container Image](https://img.shields.io/badge/GHCR-container%20image-2496ED?style=flat-square&logo=docker&logoColor=white)](./docs/container-image.md)
[![Python and uv](https://img.shields.io/badge/Python-uv-3776AB?style=flat-square&logo=python&logoColor=white)](./pyproject.toml)
[![LangGraph Workflows](https://img.shields.io/badge/LangGraph-agentic%20workflows-111827?style=flat-square)](./docs/architecture.md)
[![License Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-16A34A?style=flat-square)](./LICENSE)

</div>

---

RCAnnon runs Kubernetes root cause analysis from a Docker Compose host. Send an incident and an allowed namespace through the browser UI, REST API, or local MCP. RCAnnon collects evidence from the configured cluster and sends it to an OpenAI-compatible model.

Choose between three workflow modes — **Quick** (`base`, low tokens, plain text), **Balanced** (`optimal`, medium tokens, schema-validated structured RCA), and **Deep** (`mas`, high tokens, multi-agent structured RCA). The same-snapshot benchmark can compare all three modes using one collection.

<div align="center">
  <img src="./docs/figures/browser-ui-demo.gif" alt="RCAnnon Browser UI dark-mode demo" width="826" />
</div>

## Documentation

- [Getting Started](./docs/getting-started.md) — GHCR Compose quick start, `.env` and dedicated read-only kubeconfig setup.
- [Container Image and Compose Deployment](./docs/container-image.md) — `compose.yaml`, `compose.build.yaml`, `compose.local-mcp.yaml`, and image verification.
- [Usage Guide](./docs/usage.md) — Browser UI walkthrough, REST API `curl` examples, and local MCP setup guides for coding agents.
- [Architecture](./docs/architecture.md) — `src/` service design, LangGraph workflows, and runtime flow.
- [Testing](./docs/testing.md) — prompt tests and opt-in same-snapshot scenario benchmarks.

## Contributing

Contributions are welcome and appreciated! See [Contributing](./CONTRIBUTING.md) for our guidelines.

## License

Licensed under the [Apache License 2.0](./LICENSE).
