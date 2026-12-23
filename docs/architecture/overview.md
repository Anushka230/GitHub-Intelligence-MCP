# Architecture

## Layers

```
frontend/ (React) -> backend/ (FastAPI, SQLite) -> ai_engine/ ...

question -> chat.py -> ai_engine/ -> local model (Ollama)
                           |
           mcp_client/          reusable MCP client: lifecycle, discovery, validation
               |
               | MCP over stdio
               v
           server.py            starts the server, registers the tools
               |
           tools/               MCP tool definitions, one module per group
               |
           github_client.py     all GitHub communication, input checks, limits
               |
               | HTTPS (httpx, 15 s timeout)
               v
           GitHub REST API
```

`models.py` (Pydantic) is used by both `github_client.py` and `tools/`.

| Layer | File | Responsibility |
|---|---|---|
| Orchestration | `ai_engine/` | Local model tool-calling loop: Ollama connection, tool definitions, bounded loop, typed answers. Read-only. It never sends the token to the model. [Details](ai-engine.md). |
| Frontend | `frontend/` | React single-page app: chat, repositories, tools, status. Talks only to the backend API. [Details](frontend.md). |
| API | `backend/` | FastAPI routes, services and SQLite storage for the frontend. [Details](backend.md). |
| Command line | `chat.py` | Reads questions, prints answers and the tools that ran, through `ai_engine`. |
| MCP client | `mcp_client/` | Reusable client for any MCP server: connect, discover tools, validate arguments, call with timeouts, typed results and errors. [Details](mcp-client.md). |
| MCP entry point | `server.py` | Creates the server, registers the tools, adds `hello`. |
| MCP tools | `tools/repositories.py`, `issues.py`, `pull_requests.py`, `code.py` | Name, arguments and description of each tool. No HTTP and no business rules. |
| Error translation | `tools/errors.py` | `tool_errors` turns `GitHubError` into `ToolError`, the only error type whose message reaches the model. |
| Data access | `github_client.py` | Requests, pagination, rate-limit handling, input validation, mapping GitHub JSON to models. |
| Contracts | `models.py` | One Pydantic model per tool result. The client checks its answers against them and MCP publishes them as each tool's output schema. |

## Key decisions

- **Client and tools are separate.** `github_client.py` knows nothing about MCP, so it is tested alone with fake HTTP responses, and `tools/` can change without touching API code.
- **Typed results.** Models use `extra="forbid"` and required fields, so a change in GitHub's answer fails loudly instead of silently dropping data. The same models serve as the output schema of every tool.
- **One error path.** Every tool is wrapped by `tool_errors`; messages are written for the model and never contain the token.
- **Read-only.** Only `GET` requests are made. A fine-grained token with read access to Contents, Issues and Pull requests is enough.
- **Own input checks.** Owners, repos, refs, limits and search text are validated in `github_client.py` with exact messages. Search filters such as `repo:`, `org:`, `user:` and `is:` are refused so a search cannot be pointed at another repository.
- **Issues are not pull requests.** GitHub's issue endpoints also return pull requests, so the client keeps them apart (see `get_issue_counts` and `list_issues`).

## Errors and limits

| Situation | Behaviour |
|---|---|
| 401 | "GitHub rejected the token", the token is never shown |
| 403 / 429 | Told apart: primary rate limit (with reset time), secondary rate limit (with retry-after seconds), or plain refusal |
| 404 / 410 / 422 | Messages say whether the repository, the item or the request was the problem |
| Network failure or timeout | "Could not reach GitHub: <error class>", no request details |
| Pagination | 100 items per page, at most 5 pages per lookup |

## Docker

```
docker compose run --rm -T server      MCP server over stdio (profile "mcp")
docker compose run --rm chat           chat.py -> ollama service (profile "chat")
```

- One image (`Dockerfile`, `python:3.12-slim`) runs both `server.py` and `chat.py`, as the non-root user `app`.
- `.dockerignore` is an allowlist: only the code and `requirements.txt` enter the build, so `.env` can never be baked into the image.
- The token is passed at run time (`-e GITHUB_TOKEN` or `env_file`). `chat.py` hands it to the server process only; the model never receives it.
- Compose runs the containers with a read-only filesystem, all capabilities dropped and `no-new-privileges`.
- `chat.py` reaches Ollama through `OLLAMA_URL` and `OLLAMA_MODEL`. Models live in a named volume, or in the folder given by `OLLAMA_MODELS_DIR`.

## Security

- The token is read from `GITHUB_TOKEN` (`.env`, gitignored) and sent only in the `Authorization` header.
- The code writes no logs of its own. The `httpx` library logs each request URL at INFO level to stderr (no headers, so no token). `chat.py` prints tool names and arguments only.
- Tests assert that the token is absent from every error message and from tool results.
- `list_my_repos` returns public repositories only unless the user explicitly asks for private ones.
