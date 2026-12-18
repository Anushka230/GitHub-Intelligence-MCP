# Architecture

## Layers

```
question -> chat.py -> local model (Ollama)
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
| Orchestration | `chat.py` | MCP client that connects the Ollama model to the tools. It never sees the token. |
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

## Security

- The token is read from `GITHUB_TOKEN` (`.env`, gitignored) and sent only in the `Authorization` header.
- There is no logging in the server or client. `chat.py` prints tool names and arguments only.
- Tests assert that the token is absent from every error message and from tool results.
- `list_my_repos` returns public repositories only unless the user explicitly asks for private ones.
