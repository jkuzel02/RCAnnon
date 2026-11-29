# Deploy with Docker Compose (Architecture v2)

RCAnnon v2 is designed to run in Docker with a single `Dockerfile` and `compose.yaml`—set `OPENAI_API_KEY` (and optional `OPENAI_BASE_URL` / `OPENAI_MODEL` in `.env` per `.env.example`), mount your read-only `kubeconfig` and `SQLite` volume, then query port `8000` via `/api` (`curl`) or `/mcp` (`FastMCP`) and choose the `base`, `optimal`, or `mas` workflow.

> **Note:** The v2 application under `src/` is currently being rebuilt following the [Architecture v2](architecture.md) blueprint. Once `src/` is implemented, `docker compose up -d --wait` will start the v2 service directly.

## Local Kind Target Cluster

```sh
bash examples/k8s/bootstrap.sh
```

This creates a minimal `kind` cluster with `metrics-server`, read-only RBAC, and a scoped `kubeconfig` for Compose.
