# Backend architecture

`backend/` is the FastAPI application the React frontend talks to. It contains no AI or GitHub logic of its own: it calls `ai_engine`, `mcp_client` and (through MCP) `server.py`, and stores conversations in SQLite. Endpoint reference: [../api-documentation/backend-api.md](../api-documentation/backend-api.md).

## Layers

```mermaid
flowchart TD
    fe["React frontend"] -->|HTTP JSON| mw
    subgraph backend
        mw["middleware: CORS · request id · timing · logging · 500 catch-all · request timeout"]
        sec["api/security: API key check · rate limits (dependencies)"]
        routes["api/routes: chat · repositories · mcp · health<br/>(HTTP only: parse, call a service, wrap in the envelope)"]
        schemas["schemas/: Pydantic request and response models, envelope"]
        subgraph services
            chat["ChatService<br/>conversations"]
            github["GithubService<br/>typed read-only calls"]
            ai["AiService<br/>one engine per question, slots, timeout"]
            mcps["McpService<br/>one connection, reconnect"]
        end
        db["db/: models · Database · ConversationRepository"]
        errors["errors.py: ApiError + translation of every internal exception"]
        cfg["config.py: Settings from environment"]
    end
    mw --> sec --> routes --> services
    routes -.-> schemas
    chat --> db
    chat --> ai
    ai --> mcps
    github --> mcps
    db --> sqlite[("SQLite")]
    ai -->|HTTP| ollama["Ollama"]
    ai --> engine["ai_engine.AiEngine"]
    engine --> mcps
    mcps --> client["mcp_client.McpClient"]
    client -->|MCP over stdio| server["server.py (GitHub MCP server)"] -->|HTTPS| gh["GitHub REST API"]
```

| Layer | Package | Rule |
|---|---|---|
| API routes | `api/routes/` | Only HTTP: validate input with Pydantic and `Path`/`Query`, call one service method, return `ApiResponse`. No business logic. |
| Schemas | `schemas/`, `models.py` | Request and response models. GitHub results reuse the models of the MCP tools (`models.py`), so the shape is defined once. |
| Services | `services/` | Business logic. They do not know about HTTP objects. They raise `ApiError` or let known internal exceptions through. |
| AI orchestration | `services/ai_service.py` | Builds an `AiEngine` for each question (restored from the stored conversation), limits concurrent questions, applies the chat timeout. |
| MCP client service | `services/mcp_service.py` | Owns the one `McpClient`, connects on start, starts the server again after a lost connection. Has `list_tools` and `call_tool`, so the engine uses it like a client. |
| Database models | `db/models.py` | `conversations`, `messages`, `tool_executions`. |
| Data access | `db/repositories.py`, `db/session.py` | All SQL is here. Short sessions. |
| Configuration | `config.py` | `Settings.from_env()`, validated. |
| Logging and errors | `logging_config.py`, `errors.py`, `main.py` | JSON logs with request ids, one error envelope, no internals in responses. |

Services are created once in the lifespan and stored on `app.state`. Routes get them through `Depends` functions in `api/deps.py`, tests replace them with `app.dependency_overrides` or pass fakes to `create_app(...)`.

## Chat flow

```mermaid
sequenceDiagram
    participant F as Frontend
    participant R as POST /chat
    participant C as ChatService
    participant D as SQLite
    participant A as AiService
    participant E as AiEngine
    participant L as Ollama
    participant M as McpService → server → GitHub

    F->>R: {message, conversation_id?}
    R->>C: send()
    C->>C: message length check
    opt conversation_id given
        C->>D: exists? last CONTEXT_MESSAGES messages
        D-->>C: history (404 if missing)
    end
    Note over C,D: session closed, nothing is held open while the model works
    C->>A: answer(question, history)
    A->>A: wait for a free slot (inside the timeout)
    A->>L: first use: model installed and supports tools?
    A->>E: new engine, restore_history(history)
    loop tool loop (bounded)
        E->>L: messages + tools
        L-->>E: tool call
        E->>M: call_tool (validated, read-only)
        M-->>E: GitHub data
    end
    E-->>A: AnswerResult
    A-->>C: AnswerResult
    C->>D: one transaction: conversation, user message, answer, tool executions
    C-->>R: ChatData
    R-->>F: {success: true, data, meta.request_id}
```

If anything fails before the last step, nothing is written.

## Database

```mermaid
erDiagram
    conversations ||--o{ messages : has
    messages ||--o{ tool_executions : "assistant answers have"
    conversations {
        string id PK "UUID"
        string title "first question, 60 chars"
        datetime created_at
        datetime updated_at "indexed, orders the history"
    }
    messages {
        int id PK
        string conversation_id FK
        string role "user or assistant"
        text content
        datetime created_at
        json meta "model, rounds, tokens, duration"
    }
    tool_executions {
        int id PK
        int message_id FK
        int position
        string tool
        json arguments
        string status
        text result_text "complete tool result"
        float duration_ms
    }
```

The schema is versioned with Alembic (`backend/migrations/`). At startup `Database.migrate()` runs `upgrade head` on the engine's own connection. A database made by `create_all` in an earlier version (tables, no `alembic_version`) is stamped with revision `0001` first, because that revision is exactly its schema. A test compares the migrated schema with the models, so a model change without a migration fails CI.

SQLite runs with `foreign_keys=ON` (deleting a conversation removes its rows), WAL mode and a 5 s busy timeout. Access is async (`aiosqlite`). Only user and assistant messages are given back to the model as context, old tool messages are not, but every tool execution stays stored for display and audit.

## Errors

```mermaid
flowchart LR
    exc["exception in a route or service"] --> known{"known type?"}
    known -- "ApiError" --> env
    known -- "validation error" --> v["422 validation_error<br/>field + message only"] --> env
    known -- "AiEngineError / McpClientError / timeout" --> t["translate(): 502 / 503 / 504<br/>fixed text, no internal detail"] --> env
    known -- "tool result is_error" --> m["map_tool_error(): 404 / 429 / 422 / 502 / 503"] --> env
    known -- "anything else" --> mw["middleware: logger.exception<br/>(traceback in the log only)"] --> e500["500 internal_error"] --> env
    env["envelope: success=false, error{code,message}, meta.request_id"]
```

## Behaviour under failure

| Situation | Behaviour |
|---|---|
| MCP server cannot start at boot | the backend starts anyway, `/health/mcp` is `503`, the next request tries to connect again |
| MCP connection lost during a call | that request gets `503 mcp_unavailable`, the connection is dropped, the next request starts the server again |
| Ollama down, model missing or without tools | `503` with a code for each, checked again after every failure |
| Slow model | `504` after `CHAT_TIMEOUT`, the loop is cancelled, nothing stored |
| Many chats at once | `MAX_CONCURRENT_CHATS` run, the others wait inside their own timeout |
| GitHub rate limit or 404 | `429` or `404` on the data endpoints, explained by the model in a chat |

## Security notes

- The GitHub token exists only in the environment of the MCP server process. Tests check that it appears in no response, no prompt and not in the database file.
- CORS lists exact origins (`*` is refused), allows `GET`, `POST`, `PATCH`, `DELETE`, `OPTIONS` and no credentials.
- **API key.** With `API_KEY` set, every route but `GET /health` and `GET /auth/status` needs `Authorization: Bearer <key>`, compared with `secrets.compare_digest`. It is a FastAPI dependency on the routers (not middleware), so Swagger UI gets an Authorize button and the 401 uses the normal error envelope. Wrong keys count per client, past `AUTH_FAIL_LIMIT_PER_MINUTE` the client is blocked even with the right key, so it can't be guessed. A missing key is not a guess.
- **Rate limits.** `backend/ratelimit.py` is a sliding window per client in memory: general, a stricter one for chat, and the failed-key limit. A refused request is not counted and not executed, the answer is `429` with `Retry-After`. Behind several worker processes each would count alone, a shared store would be needed then. The client address is the socket address; `TRUST_PROXY=true` uses the last `X-Forwarded-For` entry, which only the proxy in front adds, so a client can't choose it.
- **Request timeout.** `TimeoutMiddleware` is a plain ASGI middleware: cancelling a `@app.middleware("http")` handler did not reach the route promptly in the tests (the 504 came only after the slow call ended). Chat gets `CHAT_TIMEOUT` + 20 s, everything else `REQUEST_TIMEOUT`.
- Direct tool execution refuses tools with a write verb in the name, the chat never offers them.
- The log never contains message text, tool results or tokens. Request logs have method, path, status, duration and request id.
- One shared key is authentication, not user accounts: whoever has it can read every conversation. Use HTTPS in front of it when it leaves your computer, the key is sent in a header.
- Without `API_KEY` the API is open. The Docker `api` service is published on `127.0.0.1` only for that reason.
