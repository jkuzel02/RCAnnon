# RCAnnon Container Image (Architecture v2)

The RCAnnon v2 container image packages the `src/` application (**FastAPI** at `/api` + **FastMCP** at `/mcp` on port `8000`, Kubernetes Evidence Service, `LangGraph` workflows, and `SQLite` store) for simple single-container Docker deployment using `.env.example` (`OPENAI_API_KEY`, optional `OPENAI_BASE_URL` and `OPENAI_MODEL`), a mounted `kubeconfig`, and one `SQLite` volume.

> **Note:** The v1 `rca/` codebase has been removed ahead of building the v2 application in `src/`. See [Architecture v2](architecture.md) for the target design.
