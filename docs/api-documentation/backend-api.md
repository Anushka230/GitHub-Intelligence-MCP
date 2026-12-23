# Backend API reference

FastAPI backend for the frontend. Base path `/api/v1`. Interactive documentation (Swagger UI) is at `/docs`, ReDoc at `/redoc`, the OpenAPI document at `/openapi.json` (switch off with `DOCS_ENABLED=false`). Architecture and flow diagrams: [../architecture/backend.md](../architecture/backend.md).

Run it:

```bash
uvicorn backend.main:app --port 8000        # Ollama must be running, GITHUB_TOKEN in .env is optional
```

## Response format

Every response, success or failure, has the same envelope and an `X-Request-ID` header with the same id as `meta.request_id`. Send your own `X-Request-ID` (letters, digits, `. _ -`, up to 64 characters) to trace a request, otherwise one is made.

```json
{ "success": true,  "data": { }, "meta": { "request_id": "9f2c…", "total": null, "limit": null, "offset": null } }
{ "success": false, "error": { "code": "github_not_found", "message": "Repository 'a/b' was not found.", "details": null }, "meta": { "request_id": "9f2c…" } }
```

`meta.total`, `limit` and `offset` are set on lists. Errors never contain a stack trace, a file path, a token or the value that failed validation. Validation errors (`422`, code `validation_error`) have `details`: a list of `{"field", "message"}`.

## Chat

### `POST /api/v1/chat`

Ask a question. The local model picks and runs read-only GitHub tools and answers from their results. The exchange is stored in SQLite.

Body: `message` (text, 1 to `MAX_MESSAGE_CHARS` characters, surrounding spaces are removed), `conversation_id` (optional UUID of an existing conversation, omit to start a new one).

`data`:

| Field | |
|---|---|
| `conversation_id` | UUID, send it back to continue |
| `message_id` | id of the stored answer |
| `answer` | text of the answer |
| `tools_used` | tool names in order |
| `tool_executions` | list of `{tool, arguments, status, result_text, duration_ms}`. `status`: `ok`, `tool_error`, `invalid_arguments`, `unknown_tool`, `malformed`, `duplicate`, `skipped`, `timeout` |
| `metadata` | `{model, rounds, stopped_reason, prompt_tokens, completion_tokens, duration_ms}` |

A CPU-only model can need minutes (the first request also loads the model). The request ends with `504` after `CHAT_TIMEOUT` seconds, waiting for a free slot counts. Nothing is stored when the request fails. A GitHub problem (missing repository, rate limit) is not an HTTP error here: the model explains it in `answer`, and the execution has `status: "tool_error"`.

Errors: `404 conversation_not_found`, `422 validation_error` or `message_too_long`, `503 ai_unavailable | ai_model_missing | ai_model_unsupported | mcp_unavailable`, `502 ai_bad_response`, `504 ai_timeout | timeout`.

### `GET /api/v1/chat/history`

Conversations, most recently active first. Query: `limit` (1 to 100, default 20), `offset` (default 0). `data`: list of `{id, title, created_at, updated_at, message_count}`; `meta.total` is the number of all conversations. The title is the first question, cut at 60 characters.

### `GET /api/v1/chat/{conversation_id}`

One conversation: the summary fields plus `messages`: `{id, role, content, created_at, tool_executions, metadata}` (`metadata` and `tool_executions` only on assistant messages). Errors: `404 conversation_not_found`, `422` for an id that is not a UUID.

## Repositories (read-only GitHub data)

All go through the MCP server, so its validation and limits apply. `owner` and `repo` must match `[A-Za-z0-9._-]{1,100}`. Results use the models of `models.py`; the field lists are in [tools.md](tools.md).

| Endpoint | Query | `data` |
|---|---|---|
| `GET /repositories` | `owner` (public repos of that user or organization; omit for the repos of the backend's GitHub token, needs a token), `limit` 1-100 (30), `sort` `updated\|created\|pushed\|name` (`updated`, only with `owner`) | list of repositories |
| `GET /repositories/{owner}/{repo}` | | repository details: description, language, stars, forks, license, topics, default branch, dates |
| `GET /repositories/{owner}/{repo}/issues` | `state` `open\|closed\|all` (`open`), `limit` 1-30 (10) | issues, newest first, pull requests left out |
| `GET /repositories/{owner}/{repo}/issues/counts` | | `{repository, issues_enabled, open, closed, total}` |
| `GET /repositories/{owner}/{repo}/pull-requests` | `state` `open\|closed\|all` (`open`), `limit` 1-100 (10) | pull requests with state `open`, `merged` or `closed`, draft flag, branches, labels |
| `GET /repositories/{owner}/{repo}/commits` | `limit` 1-30 (10) | commits: short sha, first line of the message, author, date, url |

GitHub problems become HTTP errors: `404 github_not_found` (repository or user missing), `404 github_empty_repository`, `429 github_rate_limited` (the message says when it resets), `403 github_forbidden`, `502 github_unavailable | github_auth_failed | bad_tool_result`, `503 github_token_missing`, `422 invalid_request`.

## MCP

### `GET /api/v1/mcp/tools`

`data`: list of `{name, description, input_schema, output_schema}`, the tools the GitHub MCP server offers. `meta.total` is the count. `503 mcp_unavailable` when the server cannot be reached.

### `POST /api/v1/mcp/tools/{tool_name}/execute`

Run one tool without the model. Body: `{"arguments": {...}}` (named arguments, checked against the tool's input schema, then again by the server).

`data`: `{tool, is_error, text, data, duration_ms}`. A tool that ran and failed (for example GitHub 404) returns `200` with `is_error: true` and the explanation in `text`.

Errors: `404 tool_not_found`, `422 invalid_tool_arguments` (nothing was sent to the server), `403 tool_not_allowed` (a tool with a write verb in its name, the API is read-only), `504 mcp_timeout`, `503 mcp_unavailable`.

## System

| Endpoint | Checks | When down |
|---|---|---|
| `GET /health` | the process and the SQLite database. `data`: `{status, version, uptime_seconds}` | `503`, `status: "down"` |
| `GET /health/ai` | Ollama is reachable, the model is installed and can call tools. `data`: `{status, model, ollama_url, tool_support, detail}` | `503` |
| `GET /health/mcp` | asks the MCP server for its tools (and starts it again if it was lost). `data`: `{status, server, connected, tool_count, detail}` | `503` |

A down health check has `success: false` and the same `data`, with the reason in `detail`.

## Error codes

| Status | Codes |
|---|---|
| 403 | `tool_not_allowed`, `github_forbidden` |
| 404 | `not_found` (unknown address), `conversation_not_found`, `tool_not_found`, `github_not_found`, `github_empty_repository` |
| 405 | `method_not_allowed` |
| 422 | `validation_error`, `message_too_long`, `invalid_tool_arguments`, `invalid_request` |
| 429 | `github_rate_limited` |
| 500 | `internal_error` (a bug, details only in the server log, quote the request id) |
| 502 | `ai_bad_response`, `ai_error`, `mcp_error`, `bad_tool_result`, `github_unavailable`, `github_auth_failed` |
| 503 | `ai_unavailable`, `ai_model_missing`, `ai_model_unsupported`, `mcp_unavailable`, `github_token_missing` |
| 504 | `ai_timeout`, `mcp_timeout`, `timeout` |

## Configuration

Environment variables or lines in `.env` (all optional). The AI engine's own settings (`OLLAMA_*`, `AI_*`) are in [ai-engine.md](ai-engine.md).

| Variable | Default | |
|---|---|---|
| `DATABASE_URL` | `sqlite+aiosqlite:///data/github_intelligence.db` | only SQLite, the folder is created |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000` | comma separated, `*` is refused. Methods `GET, POST, OPTIONS`, no cookies |
| `LOG_LEVEL`, `LOG_FORMAT` | `INFO`, `json` | `text` for readable lines |
| `CHAT_TIMEOUT` | `420` | seconds for one chat answer |
| `MCP_CONNECT_TIMEOUT`, `MCP_CALL_TIMEOUT` | `30`, `60` | seconds |
| `HEALTH_TIMEOUT` | `10` | seconds for a dependency check |
| `MAX_MESSAGE_CHARS` | `4000` | |
| `MAX_CONCURRENT_CHATS` | `1` | questions answered at the same time, more wait for a slot |
| `CONTEXT_MESSAGES` | `20` | earlier messages sent to the model with a follow-up |
| `DOCS_ENABLED` | `true` | Swagger UI, ReDoc and `/openapi.json` |

The GitHub token is not a backend setting: it is read from `GITHUB_TOKEN` and passed only to the MCP server process. It is never in a response, a log line, the database or a prompt.
