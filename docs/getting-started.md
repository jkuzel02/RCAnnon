# Getting Started

RCAnnon currently ships the **backend service only** (`rcannon.server:create_app` on port `8000`): a bearer-authenticated **FastAPI** REST API at `/api` and an opt-in local **FastMCP** server at `/mcp` (Streamable HTTP). There is no browser UI yet.

## 1. Create `.env`

Copy `.env.example` without overwriting an existing `.env`:

```sh
[ -e .env ] || cp .env.example .env
```

## 2. Configure `OPENAI_API_KEY`

Enter only `OPENAI_API_KEY` in `.env` (your OpenAI or OpenAI-compatible provider key).

## 3. Start and Verify

Start the backend container and check its status:

```sh
docker compose up -d
docker compose ps
```

This confirms container startup only; it does not verify `OPENAI_API_KEY` or RCA analysis.

For real cluster analysis, see [Configuration for Real Analysis](container-image.md#configuration-for-real-analysis). See [REST API and Local MCP Reference](api.md) for all endpoints and error codes, and [Container Image and Compose Deployment](container-image.md) for full configuration, Kind/MCP overlays, and troubleshooting.
