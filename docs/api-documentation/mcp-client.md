# MCP client API

Reference for the `mcp_client` package. How it works inside: [architecture/mcp-client.md](../architecture/mcp-client.md).

```python
import asyncio
from mcp_client import McpClient, github_server_config

async def main():
    async with McpClient(github_server_config()) as client:
        for tool in await client.list_tools():
            print(tool.name, "-", tool.description.splitlines()[0])

        result = await client.call_tool("get_branches", {"owner": "python", "repo": "cpython", "limit": 5})
        if result.is_error:
            print("the tool said:", result.text)
        else:
            print(result.data)          # a list of dicts

asyncio.run(main())
```

## McpClient

| Member | Description |
|---|---|
| `McpClient(config, *, registry=None)` | `config` is a `ServerConfig`. Pass a shared `ToolRegistry` to collect the tools of several servers. |
| `McpClient.for_server(server, *, name="embedded", **timeouts)` | Talk to an `MCPServer` object in the same process, no subprocess. For tests and embedding. |
| `await connect()` | Start the server, handshake, discover the tools. Does nothing when connected. Raises `McpConnectionError` or `McpTimeoutError`. |
| `await list_tools(*, refresh=False)` | The tools found on connect (`list[ToolInfo]`). `refresh=True` asks the server again. |
| `await call_tool(name, arguments=None, *, timeout=None)` | Validate the arguments, call the tool, return a `ToolResult`. `timeout` overrides `config.call_timeout`. |
| `await close()` | Close the connection and stop the process. Safe to call twice. |
| `connected` | `True` between a successful `connect()` and `close()` or a lost connection. |
| `registry` | The `ToolRegistry`. |
| `name` | The server name from the config. |

`async with McpClient(...) as client` calls `connect()` and `close()`. Every method can be used from any task.

## ServerConfig

| Field | Default | Description |
|---|---|---|
| `name` | required | Short name, used in logs and in `ToolInfo.server` |
| `transport` | `"stdio"` | The only transport so far |
| `command`, `args` | required, `[]` | The process to start |
| `env` | `{}` | Extra environment of the process. Not shown in `repr`. |
| `cwd` | `None` | Working directory |
| `connect_timeout` | 30 s | Start, handshake and tool discovery |
| `call_timeout` | 60 s | One tool call |

`github_server_config(root=..., connect_timeout=..., call_timeout=...)` returns the config for this project's `server.py` and passes `GITHUB_TOKEN` on when it is set.

## ToolInfo

`server`, `name`, `description`, `input_schema` (JSON Schema of the arguments), `output_schema` (JSON Schema of the result, or `None`). Immutable.

## ToolResult

| Field or method | Description |
|---|---|
| `server`, `tool` | where the result comes from |
| `is_error` | the tool ran and reported a failure |
| `text` | the text of the answer, or the error message without the server's prefix |
| `data` | the structured result: a dict, or the list or value unwrapped from `{"result": ...}`. `None` for plain text or an error. |
| `duration_ms` | time of the call |
| `raise_for_error()` | raise `McpToolError` if `is_error`, else return the result |
| `parse(model)` | validate `data` against a Pydantic model or a type, for example `result.parse(list[BranchRow])`. Raises `McpResponseError` when it does not fit. |

## ToolRegistry

`get(name, server=None)`, `tools(server=None)`, `names(server=None)`, `replace_server(server, tools)`, `remove_server(server)`, `name in registry`, `len(registry)`, iteration. `get` without `server` raises `McpAmbiguousToolError` when two servers offer the name.

## Argument validation

`call_tool` checks the arguments against `ToolInfo.input_schema` before sending. Text that looks like the wanted type is converted (`"30"` for an integer, `"true"` for a boolean), anything else that does not fit raises `McpInvalidArgumentsError` with one line per mistake in `problems`:

```python
try:
    await client.call_tool("get_branches", {"owner": 5, "limit": "many"})
except McpInvalidArgumentsError as error:
    print(error.problems)
    # ["arguments: 'repo' is a required property",
    #  "limit: 'many' is not of type 'integer'",
    #  "owner: 5 is not of type 'string'"]
```

## Errors

All derive from `McpClientError`: `McpConnectionError`, `McpTimeoutError`, `McpNotConnectedError`, `McpProtocolError` (`code`), `McpToolNotFoundError`, `McpAmbiguousToolError`, `McpInvalidArgumentsError` (`tool`, `problems`), `McpResponseError`, `McpToolError` (`tool`). See the table in the architecture page.

## Logging

Logger `mcp_client`. Enable it with `logging.basicConfig(level=logging.INFO)`. Argument values and the environment are never logged.
