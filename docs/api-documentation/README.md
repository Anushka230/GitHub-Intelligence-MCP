# API documentation

- [backend-api.md](backend-api.md): the REST API of the FastAPI backend: endpoints, envelope, error codes, settings.
- [ai-engine.md](ai-engine.md): the local AI engine (`ai_engine`): settings, `AiEngine`, results, errors.
- [mcp-client.md](mcp-client.md): the reusable MCP client (`mcp_client`): methods, results, errors, logging.
- [tools.md](tools.md): every MCP tool with its description, arguments, defaults and result fields. It is generated from the running server (`python scripts/generate_tool_docs.py`) and a test fails when it is out of date.

## Tool groups

| Group | Module | Tools |
|---|---|---|
| Repositories | `tools/repositories.py` | `get_repositories`, `get_repository_details`, `search_repositories`, `get_repository_languages`, `list_my_repos` |
| Issues | `tools/issues.py` | `get_issue_counts`, `list_issues`, `get_issue_details`, `search_issues`, `get_old_issues`, `get_issues_by_label`, `get_issues_by_assignee` |
| Pull requests | `tools/pull_requests.py` | `get_pull_requests`, `get_pull_request_details`, `get_pull_request_files` |
| Code and activity | `tools/code.py` | `get_commits`, `get_commit_details`, `get_branches`, `get_file_content`, `search_code` |

`hello` in `server.py` only checks that the server runs.

## Conventions

- Every tool is read-only.
- Results are typed (`models.py`) and published as the tool's output schema.
- `limit` arguments are validated; the allowed range is in each tool's description.
- Errors come back as a readable message (`ToolError`), never as a stack trace, and never contain the token.
