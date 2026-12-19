# Using RCAnnon MCP with OpenCode

Connect OpenCode to RCAnnon's local Streamable HTTP MCP server at `http://127.0.0.1:8000/mcp`.

![RCAnnon MCP demo in OpenCode](../figures/mcp-demo-opencode.gif)

## Prerequisites

Start RCAnnon with local MCP enabled (see [Local MCP](../user-guide.md#local-mcp)):

```sh
docker compose -f compose.yaml -f examples/local-mcp/compose.yaml up -d
```

If your shell sets `HTTP_PROXY` or `HTTPS_PROXY`, bypass the proxy for loopback:

```sh
export NO_PROXY="127.0.0.1,localhost,::1"
```

## Setup via `opencode.json`

Add `rcannon` as a remote Streamable HTTP MCP server in your global config (`~/.config/opencode/opencode.json`) or a project-level `opencode.json`. Because RCAnnon's local `/mcp` endpoint is loopback-only and does not use OAuth, disable automatic OAuth discovery with `"oauth": false`.

**OpenCode 2.x (`mcp.servers`):**

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "rcannon": {
        "type": "remote",
        "url": "http://127.0.0.1:8000/mcp",
        "oauth": false
      }
    }
  }
}
```

**OpenCode 1.x (`mcp`):**

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "rcannon": {
      "type": "remote",
      "url": "http://127.0.0.1:8000/mcp",
      "oauth": false
    }
  }
}
```

## Setup via CLI (OpenCode 2.x)

If your OpenCode version includes the `mcp add` subcommand, you can register the server from the terminal:

```sh
opencode mcp add rcannon --url http://127.0.0.1:8000/mcp
```

Add `--global` to store the entry in your user-level config.

## Try it out

Restart OpenCode (or check MCP connection status with `opencode mcp list` / `/status`), then ask:

- *"Call `list_workflows` on the `rcannon` MCP server."*
- *"Use RCAnnon `analyze_incident` in namespace `demo` with workflow `balanced` to investigate `orders-api` CrashLoopBackOff."*
