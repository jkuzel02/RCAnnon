# Using RCAnnon MCP with Mistral Vibe

Connect Mistral Vibe (`vibe`) to RCAnnon's local Streamable HTTP MCP server at `http://127.0.0.1:8000/mcp`.

![RCAnnon MCP demo in Mistral Vibe](../figures/mcp-demo-mistral-vibe.gif)

## Prerequisites

Start RCAnnon with local MCP enabled (see [Local MCP](../user-guide.md#local-mcp)):

```sh
docker compose -f compose.yaml -f examples/local-mcp/compose.yaml up -d
```

Ensure your Mistral provider credentials (such as `MISTRAL_API_KEY` or keyring credentials) are configured for `vibe`. If your shell sets `HTTP_PROXY` or `HTTPS_PROXY`, bypass the proxy for loopback:

```sh
export NO_PROXY="127.0.0.1,localhost,::1"
```

## Persistent setup (CLI)

Register RCAnnon using the Vibe CLI:

```sh
vibe mcp add rcannon \
  --url http://127.0.0.1:8000/mcp \
  --transport streamable-http
```

## Workspace configuration (`.vibe/config.toml`)

To scope RCAnnon to a single project directory, add an `[[mcp_servers]]` block to `.vibe/config.toml`:

```toml
[[mcp_servers]]
name = "rcannon"
transport = "streamable-http"
url = "http://127.0.0.1:8000/mcp"
```

## Try it out

Start `vibe` and ask:

- *"Call `list_workflows` on the `rcannon` MCP server."*
- *"Use RCAnnon to analyze `orders-api` startup failures in namespace `demo` with workflow `balanced`."*

To remove the CLI-registered server later:

```sh
vibe mcp remove rcannon
```
