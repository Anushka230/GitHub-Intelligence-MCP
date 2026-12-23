# Changelog

Format based on [Keep a Changelog](https://keepachangelog.com/). The project has no tagged releases yet.

## [Unreleased]

### Added
- Backend hardening: API-key authentication (`API_KEY`, Bearer, constant-time compare, `/auth/status`, failed-attempt lockout), in-memory sliding-window rate limits (general, chat, wrong keys) with `429` and `Retry-After`, `REQUEST_TIMEOUT` (`504 request_timeout`), `PATCH` and `DELETE /api/v1/chat/{id}`, Alembic migrations run at startup (databases made by `create_all` are stamped, a test checks models and migrations for drift). 41 new backend tests.
- Frontend: API-key login and sign out, rename and delete in the conversation sidebar, `Retry-After` shown for 429. 26 new tests (98 in total).
- Docker: `api` and `web` services (`docker compose --profile web up -d --build`), `frontend/Dockerfile` (Node build, unprivileged nginx that forwards `/api`), a `/data` volume for the database.
- `alembic` in `requirements.txt`.
- `frontend/`: React 18 + TypeScript + Vite app with a chat (conversation list, Markdown answers, tool cards, stop button), a repository browser, an MCP tool runner and a status bar. Typed API client with one error type, request cancellation and timeouts. 72 Vitest tests, a `frontend` job in CI (typecheck, tests, build). Documented in `frontend/README.md` and `docs/architecture/frontend.md`.
- `backend` package: FastAPI application with versioned endpoints under `/api/v1` for chat (stored conversations), repositories, issues, pull requests, commits, MCP tools and health checks. Layers: routes, Pydantic schemas, services (chat, GitHub, AI, MCP), SQLAlchemy models and repository on SQLite, settings, structured JSON logging with request ids, one error envelope, CORS for the frontend. Documented in `docs/api-documentation/backend-api.md` and `docs/architecture/backend.md`, Swagger UI at `/docs`.
- `AiEngine.restore_history()` to continue a stored conversation.
- `fastapi`, `uvicorn`, `sqlalchemy` and `aiosqlite` in `requirements.txt`.
- `ai_engine` package: `AiEngine` (tool-calling loop with `ask`, `start`, `reset`), `OllamaService` (retries, model capability check, strict reply parsing), `AiConfig` (environment variables), typed `AnswerResult` and `ToolExecution` records, one exception class per model failure. Bounded by rounds, tool calls and duplicate detection, read-only (write-verb tools are never offered). Documented in `docs/architecture/ai-engine.md` and `docs/api-documentation/ai-engine.md`.
- `chat.py` shows each executed tool and a summary line (model, rounds, time, tokens), loads `.env`, and `AI_LOG_LEVEL=INFO` logs the whole flow.
- `mcp_client` package: a reusable MCP client (`McpClient` with `connect`, `list_tools`, `call_tool`, `close`), `ServerConfig`, `ToolRegistry`, typed `ToolInfo` and `ToolResult`, argument validation, timeouts, logging and one exception class per failure. Documented with flow diagrams in `docs/architecture/mcp-client.md` and `docs/api-documentation/mcp-client.md`.
- Docker support: `Dockerfile`, allowlist `.dockerignore`, `docker-compose.yml` (server, ollama and chat services), `scripts/docker_smoke_test.py` and a CI job that builds the image and runs it.
- `chat.py` reads `OLLAMA_URL` and `OLLAMA_MODEL` from the environment and passes `GITHUB_TOKEN` to the server process only.
- Rate-limit handling that tells apart the primary limit (with reset time), the secondary limit (with retry-after seconds) and a plain 403 (#1).
- `docs/api-documentation/tools.md`, generated from the registered tools, with a test that fails when it is stale (#1).
- `docs/architecture/overview.md`, `docs/api-documentation/README.md` and this changelog.

### Changed
- `DELETE /api/v1/chat/history` is now `422` (it reads "history" as a conversation id) instead of `405`.
- CORS allows `PATCH`, `DELETE` and the `Authorization` header.
- `chat.py` is only the command line now, the model code moved to `ai_engine`. `OLLAMA_URL` is the base address (`http://localhost:11434`), the old `.../api/chat` form still works. The model gets temperature 0 by default.
- A tool timeout goes back to the model as the tool message, so it can explain it, instead of ending the question.
- `chat.py` uses `McpClient`. A wrong argument or unknown tool from the model goes back to it as the tool message, a lost server or a timeout prints the reason.
- The Docker image includes `mcp_client/`. `requirements.txt` lists `anyio` and `jsonschema`, which are imported directly.
- Tool descriptions of `search_issues`, `get_old_issues`, `get_issues_by_label`, `get_issues_by_assignee`, `get_repository_details`, `get_repository_languages` and `search_repositories` reworded after measuring which tool the local model picks.
- `SYSTEM_PROMPT` in `chat.py` sends old, assigned and labeled issue questions to their own tools. First tool choice on a set written before the change: 66% -> 93%.
- Tool descriptions rewritten to about half the length, each starting with the question it answers. First tool choice of the local model: 45% -> 97% on the 16 test questions, 87% on 16 reworded ones.
- Added `scripts/eval_tool_selection.py` to measure this.
- `chat.py` prints answers as UTF-8, so the Windows console no longer crashes on some characters (#4).
- `server.py` split into the `tools/` package: `repositories`, `issues`, `pull_requests`, `code`. A shared `tool_errors` decorator replaces the try/except repeated in every tool. Tool schemas and descriptions are unchanged (#2).

## Earlier work (2026-12-14 to 2026-12-17)

See `git log` and `PROJECT_LEARNING_NOTES.md`. In short: read-only MCP tools over the GitHub REST API (repositories, issues, pull requests, commits, branches, file content, code search), Pydantic-typed results, input validation, pagination, a local Ollama chat client, offline tests and a GitHub Actions workflow.
