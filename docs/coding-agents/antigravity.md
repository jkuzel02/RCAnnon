# Using RCAnnon MCP with Antigravity

Connect Antigravity (`agy`) to RCAnnon's local Streamable HTTP MCP server at `http://127.0.0.1:8000/mcp`.

![RCAnnon MCP demo in Antigravity](../figures/mcp-demo-antigravity.gif)

## Prerequisites

Start RCAnnon with local MCP enabled (see [Local MCP](../user-guide.md#local-mcp)):

```sh
docker compose -f compose.yaml -f examples/local-mcp/compose.yaml up -d
```

If your shell sets `HTTP_PROXY` or `HTTPS_PROXY`, bypass the proxy for loopback:

```sh
export NO_PROXY="127.0.0.1,localhost,::1"
```

## Setup (CLI)

Register RCAnnon with the Antigravity CLI:

```sh
agy mcp add --type http rcannon http://127.0.0.1:8000/mcp
```

This adds an entry under `mcpServers.rcannon` in `~/.gemini/config/mcp_config.json`.

## Manual JSON configuration

Alternatively, add `rcannon` directly to `~/.gemini/config/mcp_config.json`:

```json
{
  "mcpServers": {
    "rcannon": {
      "url": "http://127.0.0.1:8000/mcp"
    }
  }
}
```

Start a new Antigravity session after editing the file so the MCP tools are loaded.

## Try it out

In a local Antigravity session, ask:

- *"Call `list_workflows` from the `rcannon` MCP server."*
- *"Run `analyze_incident` with RCAnnon in namespace `demo` using workflow `balanced` for `orders-api` CrashLoopBackOff."*

To remove the server later:

```sh
agy mcp remove rcannon
```
