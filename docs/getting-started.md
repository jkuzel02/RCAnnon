# Getting Started

RCAnnon is currently transitioning to **Architecture v2** (`src/`): a minimal Docker-first service on port `8000` exposing **FastAPI** at `/api` (for `curl` / HTTP and `tests/benchmarks/`) and **FastMCP** at `/mcp` (Streamable HTTP for AI coding assistants like Antigravity, Codex, Claude Code, OpenCode, and Vibe) with selectable `LangGraph` workflows (`base`, `optimal`, `mas`).

## What Works Today

- **Prompt & scenario validation (offline):**
  ```sh
  uv sync
  uv run --no-sync pytest tests/prompt_checks -rx
  ```
- **Minimal Kind lab (16 scenarios in `scenarios/01`–`scenarios/16`):**
  ```sh
  bash examples/k8s/bootstrap.sh
  kubectl --context kind-local apply -f scenarios/01/manifest.yaml
  ```

For the v2 design blueprint, see [Architecture v2](architecture.md).
