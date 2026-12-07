# Using RCAnnon MCP with Codex

Connect Codex to RCAnnon's local Streamable HTTP MCP server at `http://127.0.0.1:8000/mcp`.

![RCAnnon MCP demo in Codex](../figures/mcp-demo-codex.gif)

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

Register the `rcannon` MCP server in Codex:

```sh
codex mcp add rcannon --url http://127.0.0.1:8000/mcp
```

Verify that Codex sees the server:

```sh
codex mcp list
```

## Ephemeral per-run setup

To attach RCAnnon for a single non-interactive or test run without modifying your user config:

```sh
codex -c 'mcp_servers.rcannon.url="http://127.0.0.1:8000/mcp"'
```

For non-interactive `codex exec` runs, approve the read-only tool explicitly if required by your approval policy:

```sh
codex exec -c 'mcp_servers.rcannon.url="http://127.0.0.1:8000/mcp"' \
  -c 'mcp_servers.rcannon.tools.list_workflows.approval_mode="approve"' \
  "Call the rcannon list_workflows tool and print the result."
```

## Try it out

In a Codex session, ask:

- *"Call `list_workflows` on the `rcannon` MCP server."*
- *"Use RCAnnon to run a `balanced` analysis in namespace `demo` for pods restarting in `CrashLoopBackOff`."*

To remove the persistent configuration later:

```sh
codex mcp remove rcannon
```
