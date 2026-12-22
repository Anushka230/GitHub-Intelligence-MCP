# AI engine

`ai_engine/` connects a local Ollama model to the MCP tools. It decides nothing about GitHub: the model chooses tools, `mcp_client` runs them against the GitHub MCP server, and the model answers from the results. It does not import `server.py`, `tools/` or `github_client.py`, and `mcp_client` does not import it.

## Where it sits

```mermaid
flowchart LR
    user["user / chat.py<br/>(later: FastAPI backend)"] --> engine
    subgraph ai_engine
        engine["AiEngine<br/>ask · start · reset"]
        ollama["OllamaService<br/>chat · check_model · retries"]
        tools["tools.py<br/>to_ollama_tools · clean_args · read-only filter"]
        cfg["AiConfig<br/>environment variables"]
    end
    engine --> ollama
    engine --> tools
    cfg --> engine
    cfg --> ollama
    ollama -->|HTTP /api/chat, /api/show| model["Ollama<br/>llama3.2:3b"]
    engine --> mcp["McpClient<br/>list_tools · call_tool"]
    mcp -->|MCP over stdio| server["server.py<br/>GitHub MCP server"]
    server -->|HTTPS| gh["GitHub REST API"]
```

## Flow of one question

"Show me the five oldest open bugs in my repository."

```mermaid
sequenceDiagram
    participant U as User
    participant E as AiEngine
    participant L as Ollama model
    participant C as McpClient
    participant S as GitHub MCP server
    participant G as GitHub REST API

    Note over E,C: start(): check_model() then list_tools(), write tools are filtered out
    U->>E: ask("five oldest open bugs ...")
    loop at most max_rounds
        E->>L: history + tool definitions
        L-->>E: tool call(s) or final text
        alt final text
            E-->>U: AnswerResult (answer, executions, metadata)
        else tool call
            E->>E: check name, clean arguments, refuse duplicates
            E->>C: call_tool(name, arguments)
            C->>C: validate arguments against the tool schema
            C->>S: tools/call
            S->>S: server-side validation and limits
            S->>G: GET /repos/.../issues
            G-->>S: JSON
            S-->>C: typed result or tool error
            C-->>E: ToolResult
            E->>E: record ToolExecution, add tool message to history
        end
    end
```

## What happens to each tool call of the model

```mermaid
flowchart TD
    call["tool call from the model"] --> budget{"tool budget<br/>used up?"}
    budget -- yes --> skipped["skipped"]
    budget -- no --> readable{"name and arguments<br/>readable?"}
    readable -- no --> malformed["malformed"]
    readable -- yes --> known{"tool offered<br/>to the model?"}
    known -- no --> unknown["unknown_tool<br/>(write tools end here)"]
    known -- yes --> dup{"same name and<br/>arguments before?"}
    dup -- yes --> duplicate["duplicate"]
    dup -- no --> run["McpClient.call_tool"]
    run --> v{"result"}
    v -- "arguments invalid" --> invalid["invalid_arguments"]
    v -- "tool reported an error<br/>(GitHub 404, rate limit)" --> terr["tool_error"]
    v -- "tool call timed out" --> timeout["timeout"]
    v -- "connection or protocol lost" --> abort["question aborted,<br/>McpClientError raised"]
    v -- ok --> ok["ok"]
```

Every status except an aborted question becomes a `tool` message, so the model sees what went wrong and can answer or correct itself.

## Failure handling

| Failure | Retried | What happens |
|---|---|---|
| Ollama not running (connect error) | yes, `OLLAMA_RETRIES` times, delay doubles | `OllamaConnectionError` |
| Ollama HTTP 5xx | yes | `OllamaResponseError` |
| Ollama HTTP 4xx | no | `OllamaResponseError` with Ollama's message |
| Model not installed (404) | no | `OllamaModelNotFoundError`, message includes `ollama pull <model>` |
| Model has no `tools` capability | no | `ModelToolSupportError`, checked once with `/api/show` before the first question |
| Model request too slow | no (a CPU model that timed out once would time out again) | `OllamaTimeoutError`, message names `OLLAMA_TIMEOUT` |
| Reply is not JSON, has no message or has the wrong types | no | `OllamaResponseError` |
| Tool call without a name, arguments not JSON or not an object | no | not run, the model is told |
| MCP tool times out | no | the model is told, status `timeout` |
| MCP connection or protocol lost | no | `McpClientError` is raised |

A failed question is removed from the history, so the next question starts clean.

## Limits that prevent endless loops

| Limit | Default | Effect |
|---|---|---|
| `AI_MAX_ROUNDS` | 5 | most model requests per question, then `stopped_reason="max_rounds"` |
| `AI_MAX_TOOL_CALLS` | 10 | when used up the model gets no tools and must answer; calls beyond it are `skipped`; a model that still asks gives `stopped_reason="max_tool_calls"` |
| duplicate calls | always | the same tool with the same arguments in one question is not run twice |
| `AI_MAX_HISTORY` | 40 | oldest whole questions are dropped, never half of one |
| `AI_MAX_TOOL_CHARS` | 8000 | a longer tool result is cut for the model, the `ToolExecution` keeps all of it |

## Read-only and server-side validation

- Tools whose name starts with a write verb (`create`, `update`, `delete`, `merge`, `close`, ...) are never offered to the model and are refused if it asks for them. All current tools only use `GET`.
- The engine calls `McpClient.call_tool`, which checks the arguments against the tool's schema, and the server checks them again (limits, allowed values, names). The only change the engine makes is removing arguments the tool does not have and `null` values.
- The GitHub token stays in the server process. It is never part of a prompt, a tool message or an `AnswerResult`.

## Design decisions

- **Separate from the client.** `AiEngine` needs only `list_tools()` and `call_tool()`, so any MCP client, or a fake in the tests, works.
- **Tool results are kept.** `AnswerResult.tool_executions` has the arguments, status, full text, structured data and duration of every call, which the CLI and a future API can show.
- **Temperature 0** by default, so the model sticks to the tool data.
- **One question at a time.** A lock protects the shared history.
