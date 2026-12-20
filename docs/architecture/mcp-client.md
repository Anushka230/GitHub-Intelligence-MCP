# MCP client

`mcp_client/` is a reusable client for MCP servers. It knows nothing about GitHub, FastAPI or a language model, so the chat client, a future API backend and the tests all use the same code. The GitHub server (`server.py`) is not duplicated, the client only talks to it.

## Where it sits

```mermaid
flowchart LR
    subgraph Consumers
        chat["chat.py<br/>(Ollama chat)"]
        api["future FastAPI backend"]
        tests["tests"]
    end
    subgraph mcp_client
        client["McpClient<br/>connect · list_tools · call_tool · close"]
        registry["ToolRegistry"]
        validation["validate_arguments"]
        models["ToolInfo · ToolResult"]
    end
    sdk["MCP SDK Client"]
    server["server.py<br/>GitHub MCP server"]
    other["another MCP server<br/>(later)"]

    chat --> client
    api -.-> client
    tests --> client
    client --> registry
    client --> validation
    client --> models
    client --> sdk
    sdk -- "stdio (JSON-RPC)" --> server
    sdk -. "stdio" .-> other
```

Adding a second server means a second `ServerConfig` (and a second `McpClient`, optionally sharing one `ToolRegistry`). Nothing else changes.

## Modules

| Module | Responsibility |
|---|---|
| `client.py` | `McpClient`: connection lifecycle, discovery, calls, timeouts, logging, error translation |
| `config.py` | `ServerConfig`: command, arguments, environment (hidden from `repr`), working directory, timeouts |
| `servers.py` | `github_server_config()`: starts this project's `server.py`, passes only `GITHUB_TOKEN` on |
| `models.py` | `ToolInfo` (name, description, input and output schema), `ToolResult` (text, structured data, error flag, duration) |
| `registry.py` | `ToolRegistry`: tools by server and name, refuses ambiguous names |
| `validation.py` | argument check against the input schema, text such as `"30"` becomes `30` |
| `errors.py` | one exception class per kind of failure |

## Connect and discover

```mermaid
sequenceDiagram
    participant App as Caller
    participant C as McpClient
    participant T as connection task
    participant S as MCP server (stdio)

    App->>C: connect()
    C->>T: start background task
    T->>S: start process, initialize
    S-->>T: capabilities
    T->>S: tools/list (all pages)
    S-->>T: tools
    T-->>C: ready (session, tools)
    C->>C: registry.replace_server(name, tools)
    C-->>App: connected
    Note over C,T: no answer within connect_timeout:<br/>task cancelled, McpTimeoutError.<br/>Process cannot start or exits: McpConnectionError
```

The connection lives in its own task. It owns the SDK transport from start to end, so `connect()` and `close()` may be called from different tasks and anyio's cancel scopes nest correctly.

## Call a tool

```mermaid
sequenceDiagram
    participant App as Caller
    participant C as McpClient
    participant R as ToolRegistry
    participant V as validate_arguments
    participant S as MCP server

    App->>C: call_tool("get_branches", {...})
    C->>R: get(name)
    R-->>C: ToolInfo
    alt unknown name
        C-->>App: McpToolNotFoundError
    end
    C->>V: check arguments against input_schema
    alt missing or wrong arguments
        C-->>App: McpInvalidArgumentsError (nothing was sent)
    end
    C->>S: tools/call (with call timeout)
    alt tool ran
        S-->>C: result (text, structured content, isError)
        C-->>App: ToolResult (is_error False, or True with the message)
    else no answer in time
        C-->>App: McpTimeoutError (client stays connected)
    else server died
        C-->>App: McpConnectionError (client lets go, not connected)
    else JSON-RPC error
        C-->>App: McpProtocolError
    end
```

A tool that ran and reported a failure ("repository not found", "rate limit reached") is a normal `ToolResult` with `is_error=True`, because an orchestrator has to hand that text to the model. Call `result.raise_for_error()` if an exception suits the caller better.

## Connection states

```mermaid
stateDiagram-v2
    [*] --> Disconnected
    Disconnected --> Connecting: connect()
    Connecting --> Connected: handshake and tools/list done
    Connecting --> Disconnected: timeout, cannot start, exits
    Connected --> Connected: call_tool, list_tools
    Connected --> Disconnected: close()
    Connected --> Disconnected: server crashes or connection lost
    Disconnected --> Connecting: connect() again
```

Calls in the Disconnected state raise `McpNotConnectedError`. After a crash the same client can `connect()` again, it starts a fresh server process.

## Errors

| Exception | When |
|---|---|
| `McpConnectionError` | the server cannot be started, exits, or the connection is lost |
| `McpTimeoutError` | connecting or one call took longer than its timeout |
| `McpNotConnectedError` | a call before `connect()` or after `close()` or a crash |
| `McpToolNotFoundError` | no tool with that name (nothing is sent) |
| `McpAmbiguousToolError` | two servers offer that name, pass `server=` to the registry |
| `McpInvalidArgumentsError` | arguments do not match the input schema, `problems` lists every mistake |
| `McpProtocolError` | the server answered with a JSON-RPC error, `code` has its number |
| `McpResponseError` | `ToolResult.parse()` got data of a different shape than the model |
| `McpToolError` | only from `ToolResult.raise_for_error()` |

All derive from `McpClientError`.

## Logging and secrets

The logger is `mcp_client`. It writes the server name, tool name, **argument names**, status (`ok` or `tool_error`) and duration, and errors at ERROR level:

```
connected: server=github tools=21
tool call started: server=github tool=get_branches arguments=['owner', 'repo']
tool call finished: server=github tool=get_branches status=ok duration_ms=412
```

Argument values and the server environment are never logged. `ServerConfig.env` is excluded from `repr`, so a token cannot appear in a traceback or a log line through the config. Tests check this.

## Decisions

- **Return tool failures, raise protocol failures.** A model needs the text of a failed tool, a backend needs an exception for a dead server. Each gets what it can use.
- **Validate before sending.** A wrong argument costs no round trip and the error names the argument. The server still validates, it has stricter rules.
- **Convert text to numbers like the server does.** A small language model sends `"limit": "30"`. The server accepted that before, so the client must not be stricter, or the model gives up. Text that cannot be converted is refused.
- **One task owns the connection.** A first version wrapped the SDK transport in `anyio.fail_after` and failed, because scopes must nest and the transport outlives the block.
- **Python 3.10.** `asyncio.TimeoutError` is a different class from `TimeoutError` before 3.11, both are handled.
- **`McpClient.for_server(server)`** runs a server object in the same process. The tests use it for tool behaviour, and the stdio tests cover what needs a real process (start, crash, hang).
