# Getting Started

RCAnnon is currently transitioning to **Architecture v2** (`src/`): a minimal Docker-first service on port `8000` exposing **FastAPI** at `/api` (for `curl` / HTTP and `tests/benchmarks/`) and **FastMCP** at `/mcp` (Streamable HTTP for AI coding assistants like Antigravity, Codex, Claude Code, OpenCode, and Vibe) with selectable `LangGraph` workflows (`base`, `optimal`, `mas`).

## What Works Today

- **Minimal Kind lab** with 16 cases in `examples/scenarios/`.

  ```sh
  bash examples/k8s/bootstrap.sh
  kubectl --context kind-local apply -f examples/scenarios/01/manifest/rca01-namespace.yaml
  kubectl --context kind-local apply -f examples/scenarios/01/manifest/
  ```

- **Prompt tests** for Base and Optimal call an OpenAI-compatible API directly. See [Testing](testing.md#prompt-tests) for setup and commands.

The [prompts guide](prompts.md) documents the Optimal prompt and the four MAS specialists and Report Synthesizer. See [Architecture v2](architecture.md) for the planned application workflows.
