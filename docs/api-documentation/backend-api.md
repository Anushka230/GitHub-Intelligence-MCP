# Backend API reference

FastAPI backend for the frontend. Base path `/api/v1`. Interactive documentation (Swagger UI) is at `/docs`, ReDoc at `/redoc`, the OpenAPI document at `/openapi.json` (switch off with `DOCS_ENABLED=false`). Architecture and flow diagrams: [../architecture/backend.md](../architecture/backend.md).

Run it:

```bash
uvicorn backend.main:app --port 8000        # Ollama must be running, GITHUB_TOKEN in .env is optional
```

## Authentication

Set `API_KEY` (at least 16 characters, for example `python -c "import secrets; print(secrets.token_urlsafe(32))"`) and every request except `GET /health` and `GET /auth/status` needs the header `Authorization: Bearer <key>`. Without `API_KEY` the API is open and the backend logs a warning at startup, which is fine on your own computer and not on a network.

| | |
|---|---|
| `GET /api/v1/auth/status` | open. `data`: `{auth_required, authenticated}`. A client calls it to know whether to ask for a key. A wrong key counts as a failed attempt |
| wrong or missing key | `401 unauthorized`, header `WWW-Authenticate: Bearer` |
| too many wrong keys | `429 too_many_failed_attempts` (default 10 a minute and client, then even the right key is refused until the window passes), so the key can't be guessed |

The key is compared in constant time, is never logged or returned, and Swagger UI has an Authorize button for it. A missing key is not counted as a guess.

## Rate limits and timeouts

Per client (the IP address, or the last `X-Forwarded-For` entry when `TRUST_PROXY=true`, which is only right behind a proxy you control, otherwise the header could be forged), in memory, in a sliding 60 second window:

| Limit | Default | Applies to |
|---|---|---|
| `RATE_LIMIT_PER_MINUTE` | 120 | every endpoint but `GET /health` |
| `CHAT_RATE_LIMIT_PER_MINUTE` | 10 | `POST /chat`, also counted in the general limit |
| `AUTH_FAIL_LIMIT_PER_MINUTE` | 10 | wrong API keys |

Over a limit: `429 rate_limited` with `Retry-After` (seconds), and the request is not executed. `0` switches a limit off. The counters live in one process, with several workers each would count alone.

`REQUEST_TIMEOUT` (default 90 s) ends any request that takes longer with `504 request_timeout`; `POST /chat` has `CHAT_TIMEOUT` + 20 s instead.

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

### `PATCH /api/v1/chat/{conversation_id}`

Rename. Body `{"title": "..."}`, 1 to 120 characters, white space is collapsed. `data`: the conversation summary. The order of the history does not change. Errors: `404 conversation_not_found`, `422 validation_error`.

### `DELETE /api/v1/chat/{conversation_id}`

Deletes the conversation with its messages and tool executions, for good. `data`: `{"deleted": true, "id": "..."}`. A second delete is `404 conversation_not_found`.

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
| 401 | `unauthorized` |
| 403 | `tool_not_allowed`, `github_forbidden` |
| 404 | `not_found` (unknown address), `conversation_not_found`, `tool_not_found`, `github_not_found`, `github_empty_repository` |
| 405 | `method_not_allowed` |
| 422 | `validation_error`, `message_too_long`, `invalid_tool_arguments`, `invalid_request` |
| 429 | `rate_limited`, `too_many_failed_attempts`, `github_rate_limited` |
| 500 | `internal_error` (a bug, details only in the server log, quote the request id) |
| 502 | `ai_bad_response`, `ai_error`, `mcp_error`, `bad_tool_result`, `github_unavailable`, `github_auth_failed` |
| 503 | `ai_unavailable`, `ai_model_missing`, `ai_model_unsupported`, `mcp_unavailable`, `github_token_missing` |
| 504 | `ai_timeout`, `mcp_timeout`, `timeout`, `request_timeout` |

## Configuration

Environment variables or lines in `.env` (all optional). The AI engine's own settings (`OLLAMA_*`, `AI_*`) are in [ai-engine.md](ai-engine.md).

| Variable | Default | |
|---|---|---|
| `DATABASE_URL` | `sqlite+aiosqlite:///data/github_intelligence.db` | only SQLite, the folder is created |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000` | comma separated, `*` is refused. Methods `GET, POST, PATCH, DELETE, OPTIONS`, no cookies |
| `LOG_LEVEL`, `LOG_FORMAT` | `INFO`, `json` | `text` for readable lines |
| `CHAT_TIMEOUT` | `420` | seconds for one chat answer |
| `MCP_CONNECT_TIMEOUT`, `MCP_CALL_TIMEOUT` | `30`, `60` | seconds |
| `HEALTH_TIMEOUT` | `10` | seconds for a dependency check |
| `MAX_MESSAGE_CHARS` | `4000` | |
| `MAX_CONCURRENT_CHATS` | `1` | questions answered at the same time, more wait for a slot |
| `CONTEXT_MESSAGES` | `20` | earlier messages sent to the model with a follow-up |
| `DOCS_ENABLED` | `true` | Swagger UI, ReDoc and `/openapi.json` |
| `API_KEY` | empty (no auth) | at least 16 characters |
| `TRUST_PROXY` | `false` | take the client address from `X-Forwarded-For` |
| `REQUEST_TIMEOUT` | `90` | seconds for any request but chat |
| `RATE_LIMIT_PER_MINUTE`, `CHAT_RATE_LIMIT_PER_MINUTE`, `AUTH_FAIL_LIMIT_PER_MINUTE` | `120`, `10`, `10` | `0` switches the first two off |

### Database migrations

The schema is versioned with Alembic (`backend/migrations/`). The backend upgrades the database to the newest version at startup. A database made by an earlier backend (no version table) is recognised and stamped with the first revision, no data is touched. After changing `backend/db/models.py`:

```bash
alembic revision --autogenerate -m "describe the change"   # then read the generated file
alembic upgrade head                                       # or just start the backend
```

A test fails when the models and the migrations disagree. SQLite can't change columns in place, so migrations use Alembic's batch mode (the table is copied).

The GitHub token is not a backend setting: it is read from `GITHUB_TOKEN` and passed only to the MCP server process. It is never in a response, a log line, the database or a prompt.
