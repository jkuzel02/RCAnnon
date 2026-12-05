<div align="center">

# RCAnnon

[![GHCR Container Image](https://img.shields.io/badge/GHCR-container%20image-2496ED?style=flat-square&logo=docker&logoColor=white)](./docs/container-image.md)
[![Python and uv](https://img.shields.io/badge/Python-uv-3776AB?style=flat-square&logo=python&logoColor=white)](./pyproject.toml)
[![LangGraph Workflows](https://img.shields.io/badge/LangGraph-agentic%20workflows-111827?style=flat-square)](./docs/architecture.md)
[![License Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-16A34A?style=flat-square)](./LICENSE)

</div>

---

RCAnnon runs Kubernetes root cause analysis from a Docker Compose host. Send an incident and an allowed namespace through the browser UI, REST API, or local MCP. RCAnnon collects evidence from the configured cluster and sends it to an OpenAI-compatible model.

Baseline returns plain text. Optimal and MAS return a report checked against a JSON schema. The same-snapshot benchmark can compare the three modes using one collection.

## Documentation

- [Getting Started](./docs/getting-started.md) — GHCR Compose quick start, `.env` and dedicated read-only kubeconfig setup.
- [Container Image and Compose Deployment](./docs/container-image.md) — `compose.yaml`, `compose.build.yaml`, `compose.local-mcp.yaml`, and image verification.
- [REST API, Browser UI, and Local MCP Reference](./docs/api.md) — endpoints, methods, output modes, error codes, and `/mcp` tools.
- [Architecture](./docs/architecture.md) — `src/` service design, LangGraph workflows, and runtime flow.
- [Testing](./docs/testing.md) — prompt tests and opt-in same-snapshot scenario benchmarks.

## Contributing

Contributions are welcome and appreciated! See [Contributing](./CONTRIBUTING.md) for our guidelines.

## License

Licensed under the [Apache License 2.0](./LICENSE).
