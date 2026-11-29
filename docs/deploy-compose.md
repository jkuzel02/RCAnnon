# Deploy with Docker Compose (Architecture v2)

RCAnnon v2 is designed to run in Docker with minimal configuration—provide your `OPENAI_API_KEY` and a read-only `kubeconfig`, then query port `8000` over HTTP (`curl`) or MCP (`FastMCP`) and choose the `base`, `optimal`, or `mas` workflow.

> **Note:** The v2 application under `src/` is currently being rebuilt following the [Architecture v2](architecture.md) blueprint. Once `src/` is implemented, `docker compose up -d --wait` will start the v2 service directly.

## Local Kind Target Cluster

```sh
bash infrastructure/k8s/bootstrap.sh
```

This creates a minimal `kind` cluster with `metrics-server`, read-only RBAC, and a scoped `kubeconfig` for Compose.
