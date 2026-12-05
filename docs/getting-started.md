# Getting Started

## Quick start

1. Copy `.env.example` without overwriting an existing `.env`:

   ```sh
   [ -e .env ] || cp .env.example .env
   ```

2. Set only `OPENAI_API_KEY` in `.env`.

3. Start RCAnnon:

   ```sh
   docker compose up -d
   ```

4. Open `http://127.0.0.1:8000` in your browser.

The page opens without a kubeconfig, but running a cluster analysis requires one.

## Run a cluster analysis

Before analyzing a cluster, configure your read-only kubeconfig, namespace allowlist, API token, UID/GID mapping, and provider settings using [Container Image and Compose Deployment](container-image.md).

Then open `http://127.0.0.1:8000`, choose a namespace and workflow (`base`, `optimal`, or `mas`), enter an incident description, and submit to view the report.

See [REST API, Browser UI, and Local MCP Reference](api.md) for endpoints and error codes, and [Container Image and Compose Deployment](container-image.md) for full settings, Kind/MCP overlays, and troubleshooting.
