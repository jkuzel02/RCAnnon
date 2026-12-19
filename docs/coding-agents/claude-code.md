# Using RCAnnon MCP with Claude Code

Connect Claude Code to RCAnnon's local Streamable HTTP MCP server at `http://127.0.0.1:8000/mcp`.

![RCAnnon MCP demo in Claude Code](../figures/mcp-demo-claude-code.gif)

## Prerequisites

Start RCAnnon with local MCP enabled (see [Local MCP](../user-guide.md#local-mcp)):

```sh
docker compose -f compose.yaml -f examples/local-mcp/compose.yaml up -d
```

If your shell sets `HTTP_PROXY` or `HTTPS_PROXY`, bypass the proxy for loopback:

```sh
export NO_PROXY="127.0.0.1,localhost,::1"
```

## Persistent setup (CLI)

Add the `rcannon` Streamable HTTP MCP server:

```sh
claude mcp add --transport http rcannon http://127.0.0.1:8000/mcp
```

Confirm that the server is registered:

```sh
claude mcp list
```

## Ephemeral per-run setup

To test RCAnnon without modifying your saved Claude Code settings, create a temporary JSON config file (for example, `rcannon-mcp.json`):

```json
{
  "mcpServers": {
    "rcannon": {
      "type": "http",
      "url": "http://127.0.0.1:8000/mcp"
    }
  }
}
```

Launch Claude Code with that config only:

```sh
claude --mcp-config rcannon-mcp.json --strict-mcp-config
```

## Try it out

In a Claude Code session, ask:

- *"List the available workflows from the `rcannon` MCP server."*
- *"Use RCAnnon `analyze_incident` on namespace `demo` with workflow `balanced` to investigate why `orders-api` exits on startup."*

To remove the persistent configuration later:

```sh
claude mcp remove rcannon
```
