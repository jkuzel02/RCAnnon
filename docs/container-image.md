# RCAnnon Container Image (Architecture v2)

The RCAnnon v2 container image will package the `src/rcannon/` application (**FastAPI** at `/api` + **FastMCP** at `/mcp` on port `8000`, Kubernetes Evidence Service, and `LangGraph` workflows) for simple stateless Docker deployment using `.env.example` (`OPENAI_API_KEY`, optional `OPENAI_BASE_URL` and `OPENAI_MODEL`) and a mounted `kubeconfig`.

> **Note:** There is no `Dockerfile` yet. The v1 `rca/` codebase and its image were removed ahead of building the v2 application in `src/`. See [Architecture v2](architecture.md) for the target design.
