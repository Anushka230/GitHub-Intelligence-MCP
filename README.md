# GitHub Intelligence MCP

[![tests](https://github.com/Anushka230/GitHub-Intelligence-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/Anushka230/GitHub-Intelligence-MCP/actions/workflows/tests.yml)

A small MCP server that lets a local AI model look things up on GitHub. You ask a question like "what are the open issues in this repo?", the model picks a tool, the server calls the GitHub REST API, and the model answers using the real data.

Everything runs on my own laptop. The model runs through Ollama, so there are no paid APIs. I built it as a way to learn Python, REST APIs, MCP and Git, and I'm adding to it as I go (see `PROJECT_LEARNING_NOTES.md` for the log).

```
question -> local model (Ollama) -> MCP server (Python) -> GitHub REST API
                 ^_______________________|
                      answer comes back
```

## Tools

| Tool | What it does |
|---|---|
| `get_repository_details(owner, repo)` | description, language, stars, forks, open issues and pull requests together, license, topics, last push |
| `list_issues(owner, repo, state="open", limit=10)` | issues newest first with state, author, assignees, labels, comment count and dates (pull requests left out), `state` is open, closed or all, `limit` 1 to 30 |
| `get_commits(owner, repo, limit=10)` | latest commits with short hash, message, author and date, `limit` 1 to 30 |
| `get_commit_details(owner, repo, ref=None, limit=30)` | one commit: full message, author, date, parents, added and deleted lines and the changed files with line counts (no diff text), `ref` is a hash, branch or tag, default the latest commit, `limit` 1 to 100 files |
| `search_code(owner, repo, query, limit=10)` | searches the code of one repo for words, returns the matching file paths, default branch only, needs a token, `path:`, `language:` and `extension:` filters work, `limit` 1 to 30 |
| `get_branches(owner, repo, limit=30, search=None)` | branches by name, `search` finds names containing some text, follows pages, `limit` 1 to 100 |
| `search_issues(owner, repo, query, state="open", limit=10, sort="best_match")` | searches the issues of one repo, `state` is open, closed or all, `sort` is best_match, newest or updated |
| `list_my_repos(limit=30, include_private=False)` | the repos owned by the token's account, needs a token |
| `get_repositories(owner, limit=30, sort="updated")` | the public repos of any user or organization, `sort` is updated, created, pushed or name, follows pages, `limit` 1 to 100 |
| `search_repositories(query, sort="best_match", limit=10)` | searches public repos by words and filters like `language:python` or `stars:>1000`, `sort` is best_match, stars, forks or updated, `limit` 1 to 30, the `is:` filter is refused |
| `get_repository_languages(owner, repo)` | the languages of a repo with bytes and percent, biggest first |
| `get_issues_by_label(owner, repo, label, state="open", limit=10)` | issues that have one label, pull requests left out, `state` is open, closed or all, `limit` 1 to 30 |
| `get_issues_by_assignee(owner, repo, assignee, state="open", limit=10)` | issues assigned to one user, `none` finds issues nobody is assigned to, `limit` 1 to 30 |
| `get_old_issues(owner, repo, days=90, limit=10)` | open issues created at least `days` days ago, oldest first, with `age_days`, `days` 1 to 3650, `limit` 1 to 30 |
| `get_issue_counts(owner, repo)` | how many issues are open and closed, pull requests are not counted |
| `get_issue_details(owner, repo, number)` | one issue: state, author, labels, assignees, milestone, comment count, dates and the text (cut at 2000 characters), pull request numbers are refused |
| `get_pull_requests(owner, repo, state="open", limit=10)` | pull requests newest first with state open, merged or closed, draft flag, author, head and base branch, labels and dates, `state` is open, closed or all, `limit` 1 to 100 |
| `get_pull_request_details(owner, repo, number)` | one pull request: state, draft flag, author, branches, reviewers, whether it can be merged, commits, added and deleted lines, changed files, dates and the text (cut at 2000 characters) |
| `get_pull_request_files(owner, repo, number, limit=30)` | the files a pull request changes, with status, added and deleted lines and the old name of a renamed file, no diff text, `limit` 1 to 100 |
| `get_file_content(owner, repo, path="", ref=None)` | the text of a file (cut at 6000 characters) or the entries of a folder, empty `path` lists the top folder, `ref` is a branch, tag or commit, binary files and files over 1 MB are refused |
| `hello(name)` | just checks that the server is running |

All tools only read data. Errors (repo not found, rate limit, no connection, bad input) come back as a readable message instead of a crash. [docs/api-documentation/tools.md](docs/api-documentation/tools.md) lists every tool with its arguments, defaults and result fields, it is generated from the server itself.

Two things are checked on purpose:
- `search_issues` and `search_code` always search the repo you named. Filters like `repo:`, `org:`, `user:` or `is:` inside the search text are refused, so a search can't be pointed somewhere else.
- Every tool checks its inputs before it sends anything: owner and repo must be plain names (`..` and `.` are refused, because they would change the address that is requested), limits must be real whole numbers in range, and `state`, `sort`, `path` and `ref` are checked too. `tests/test_all_tools.py` runs the same checks, the error cases and the token checks against every tool.
- The token is only sent in the `Authorization` header to `api.github.com`, redirects are not followed, no tool writes anything, and error messages never contain the token.
- `list_my_repos` leaves private repos out unless `include_private` is a real `true`. Text like `"yes"` is refused.

## Setup

Developed and used on Windows 11 with 12 GB of RAM, no GPU. Needs Python 3.10 or newer and [Ollama](https://ollama.com). The tests run on Linux in GitHub Actions on every push. I also followed the Linux steps below in a clean Ubuntu 24.04 container (Python 3.12): install, all tests, the MCP client against the server, and `chat.py` answering a question. In that container Ollama itself was not installed, it talked to the Ollama on my Windows PC. I have not tried macOS.

Windows (PowerShell):

```powershell
git clone https://github.com/Anushka230/GitHub-Intelligence-MCP.git
cd GitHub-Intelligence-MCP

python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt

ollama pull llama3.2:3b
```

Linux and macOS:

```bash
# Debian and Ubuntu only: python3 -m venv needs this package
sudo apt install python3-venv

git clone https://github.com/Anushka230/GitHub-Intelligence-MCP.git
cd GitHub-Intelligence-MCP

python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt

ollama pull llama3.2:3b
```

Without the `python3-venv` package Debian and Ubuntu stop at `python3 -m venv` with "ensurepip is not available". On Linux and macOS install Ollama first from [ollama.com/download](https://ollama.com/download). If `ollama pull` says it can't connect, start it with `ollama serve` in another terminal.

- The pip upgrade line is optional. A new virtual environment ships an old pip and prints a harmless "newer version available" warning.
- If PowerShell refuses to run `activate` ("running scripts is disabled"), run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once and try again. You can also skip activating and call `.venv\Scripts\python.exe` directly.

### GitHub token (optional)

Without a token GitHub allows 60 requests an hour, which is enough to try it. With a token it is 5000 an hour. `list_my_repos` only works with a token. A token can also read your private repos, so the other tools will work on a private repo if you ask about it, and `get_file_content` can read the text of its files. Only give the token access to what you are fine with the tools reading.

1. On GitHub go to Settings, Developer settings, Personal access tokens, Fine-grained tokens.
2. Give it read-only access to Contents, Issues and Pull requests.
3. Copy `.env.example` to `.env` (`Copy-Item .env.example .env` in PowerShell, `cp .env.example .env` on Linux and macOS) and put the token in it:

```
GITHUB_TOKEN=github_pat_...
```

`.env` is in `.gitignore`, so it never gets committed.

## Running it

With the virtual environment active, these commands are the same on Windows, Linux and macOS.

Chat with the model (Ollama has to be running):

```bash
python chat.py                                   # interactive, empty line to quit
python chat.py "How many stars does modelcontextprotocol/python-sdk have?"
```

Things that worked for me:
- "What were the last 3 commits in Anushka230/GitHub-Intelligence-MCP?"
- "Show me the 3 newest closed issues in modelcontextprotocol/python-sdk."
- "Is there a branch with startup-cost in its name in modelcontextprotocol/python-sdk?"
- "How many open issues in modelcontextprotocol/python-sdk mention timeout? Show me the newest two."
- "List my 5 most recently updated repositories." (needs a token)

`chat.py` starts `server.py` itself. The server can also be used by any other MCP client, it speaks MCP over stdio.

Tests:

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The tests use fake GitHub responses, so they don't need internet or a token.

## Running it with Docker

Needs Docker with Compose. The token is optional and is never baked into the image.

```
docker build -t github-intelligence-mcp .
```

**As an MCP server** (what an MCP client such as Claude Desktop starts). Put `GITHUB_TOKEN=...` in `.env`, or pass `-e GITHUB_TOKEN`:

```
docker compose run --rm -T server
docker run -i --rm -e GITHUB_TOKEN github-intelligence-mcp
```

For an MCP client config, the command is `docker` and the arguments are `run -i --rm -e GITHUB_TOKEN github-intelligence-mcp`.

**With the local model** (Ollama runs in a container too):

```
docker compose --profile chat up -d ollama
docker compose exec ollama ollama pull llama3.2:3b
docker compose run --rm chat
```

Models are kept in a Docker volume. To reuse models you already downloaded, set `OLLAMA_MODELS_DIR` first, for example `OLLAMA_MODELS_DIR=E:/Dev/ollama-models`. Ollama in a container runs on the CPU only.

`python scripts/docker_smoke_test.py` starts the built image, lists the tools, calls `hello` and checks that the image has no `.env` file. CI runs it on every push.

## Using the MCP client

`mcp_client/` is a small, reusable MCP client. `chat.py` uses it, and so can a backend or a script. It starts the server, discovers the tools, checks the arguments against their schema and calls them with timeouts:

```python
import asyncio
from mcp_client import McpClient, github_server_config

async def main():
    async with McpClient(github_server_config()) as client:
        print([tool.name for tool in await client.list_tools()])
        result = await client.call_tool("get_branches", {"owner": "python", "repo": "cpython", "limit": 5})
        print(result.text if result.is_error else result.data)

asyncio.run(main())
```

A tool that fails ("repository not found") comes back as a result with `is_error`, a crashed server or a timeout raises an exception. Reference: [docs/api-documentation/mcp-client.md](docs/api-documentation/mcp-client.md), flow diagrams: [docs/architecture/mcp-client.md](docs/architecture/mcp-client.md).

## Using the AI engine

`ai_engine/` is the layer between the local model and the MCP client. `chat.py` is a thin command line on top of it, and a backend can use it the same way. It checks that the model supports tool calling, gives the model the tools the server offers, runs the tool calls through `mcp_client`, feeds the results back and returns the answer with a record of every tool that ran:

```python
import asyncio
from ai_engine import AiConfig, AiEngine, OllamaService
from mcp_client import McpClient, github_server_config

async def main():
    config = AiConfig.from_env()
    async with McpClient(github_server_config()) as client, OllamaService(config) as llm:
        result = await AiEngine(client, llm, config).ask("Show me the 5 oldest open issues in modelcontextprotocol/python-sdk")
        print(result.answer, result.tools_used, result.tool_executions[0].status)

asyncio.run(main())
```

`chat.py` prints `[tool] name(arguments)` for every tool it runs and a `[done]` line with the model, rounds, time and tokens. Everything is read-only: tools with a write verb in the name are never offered to the model, and the server still checks every argument. The loop is bounded (5 model requests and 10 tool calls per question, repeated identical calls are not run again).

Settings are environment variables or lines in `.env`, all optional: `OLLAMA_URL`, `OLLAMA_MODEL`, `OLLAMA_TIMEOUT`, `OLLAMA_RETRIES`, `OLLAMA_TEMPERATURE`, `OLLAMA_NUM_CTX`, `OLLAMA_KEEP_ALIVE`, `AI_MAX_ROUNDS`, `AI_MAX_TOOL_CALLS`, `AI_MAX_HISTORY`, `AI_MAX_TOOL_CHARS` and `AI_LOG_LEVEL=INFO` (see `.env.example`). The model must support tools, `llama3.2:3b` does (Ollama reports the `tools` capability for it). Reference: [docs/api-documentation/ai-engine.md](docs/api-documentation/ai-engine.md), flow diagrams: [docs/architecture/ai-engine.md](docs/architecture/ai-engine.md).

## Backend API

`backend/` is a FastAPI application for the frontend: chat with stored conversations (SQLite), read-only GitHub endpoints, the MCP tools, and health checks. It uses `ai_engine`, `mcp_client` and the MCP server, and keeps the GitHub token on the backend only.

```bash
uvicorn backend.main:app --port 8000     # Ollama has to be running
```

Swagger UI is at http://localhost:8000/docs. Every response has the same envelope (`success`, `data` or `error`, `meta.request_id`). Settings (`DATABASE_URL`, `CORS_ORIGINS`, `CHAT_TIMEOUT`, `LOG_FORMAT`, ... all optional) are listed in `.env.example`.

| Endpoint | |
|---|---|
| `POST /api/v1/chat`, `GET /api/v1/chat/history`, `GET`, `PATCH` (rename), `DELETE /api/v1/chat/{conversation_id}` | ask the assistant, list, read, rename and delete conversations |
| `GET /api/v1/repositories`, `/{owner}/{repo}`, `/{owner}/{repo}/issues`, `/issues/counts`, `/pull-requests`, `/commits` | GitHub data |
| `GET /api/v1/mcp/tools`, `POST /api/v1/mcp/tools/{tool_name}/execute` | list and run MCP tools |
| `GET /api/v1/health`, `/health/ai`, `/health/mcp`, `GET /api/v1/auth/status` | liveness, Ollama, MCP server, is a key needed |

Reference: [docs/api-documentation/backend-api.md](docs/api-documentation/backend-api.md), architecture and flow diagrams: [docs/architecture/backend.md](docs/architecture/backend.md). 
**Security.** Set `API_KEY` in `.env` (16+ characters) and every request but the liveness check needs `Authorization: Bearer <key>`; the web app asks for it. Requests are rate limited per client (429 with `Retry-After`), a slow request ends with 504, and the database schema is migrated with Alembic at startup. Without `API_KEY` the API is open, so keep it on localhost.

### Backend and web app in Docker

```bash
docker compose --profile web up -d --build
docker compose exec ollama ollama pull llama3.2:3b     # once
```

Open http://localhost:8080. nginx serves the React build and forwards `/api` to the `api` service, so there is no CORS. Both ports are published on `127.0.0.1` only. Put `GITHUB_TOKEN` and `API_KEY` in `.env`; the conversations live in the `api-data` volume.

## Frontend

`frontend/` is a React + TypeScript app (Vite) for the backend: a chat with stored conversations and the tools the model used, a repository browser (details, issues, pull requests, commits), a page to run the MCP tools directly, and status lights for the backend, the AI model and the tool server.

```bash
uvicorn backend.main:app --port 8000       # terminal 1 (Ollama running)
cd frontend && npm install && npm run dev  # terminal 2, open http://localhost:5173
```

In development Vite forwards `/api` to the backend. Details, scripts and the production build: [frontend/README.md](frontend/README.md), architecture: [docs/architecture/frontend.md](docs/architecture/frontend.md).

## What's in the repo

| Path | Purpose |
|---|---|
| `server.py` | starts the MCP server and registers the tools |
| `tools/` | the MCP tools, one module per group: `repositories.py`, `issues.py`, `pull_requests.py`, `code.py`. `errors.py` turns GitHub errors into messages the model can read |
| `github_client.py` | calls the GitHub API, handles errors, pagination and input checks |
| `models.py` | the Pydantic model of every tool result, the client checks its answers against them and the server publishes them as the output schema of each tool |
| `mcp_client/` | the reusable MCP client: connection, tool discovery, argument checks, timeouts, typed results and errors |
| `ai_engine/` | the local AI engine: Ollama connection, tool definitions for the model, the bounded tool loop, typed answers with the executed tools |
| `backend/` | the FastAPI backend: routes, schemas, services, SQLite storage, settings, error handling |
| `frontend/` | the React app: chat, repository browser, tool runner, status bar. Tests with Vitest |
| `chat.py` | command line chat on top of `ai_engine` |
| `docs/api-documentation/tools.md` | every tool with arguments and result fields, made by `scripts/generate_tool_docs.py` (a test fails if it is out of date) |
| `scripts/eval_tool_selection.py` | asks the local model 16 questions and counts which tool it picks first (needs Ollama, `--paraphrased` uses other wording) |
| `Dockerfile`, `docker-compose.yml`, `.dockerignore` | one image for the server and the chat client, and a Compose file with the server, Ollama and chat services |
| `scripts/docker_smoke_test.py` | starts the built image as an MCP server and checks it answers |
| `tests/` | pytest tests |
| `learning/` | seven small scripts I wrote to learn the GitHub REST API before using it in the server |
| `mcp_learning/` | a tiny calculator MCP server and clients, over stdio and over HTTP, plus a script that sends the raw messages |
| `.env.example` | template for the `.env` file |
| `PROJECT_LEARNING_NOTES.md` | what I did and learned each session |

## Limits

- `llama3.2:3b` is small. With the current tool descriptions and system prompt it picked the right tool first in 93% to 100% of tries on four sets of questions I had not tuned on (before the descriptions were rewritten it was 45% on my first set of 16). The sets are in `scripts/eval_tool_selection.py`. It still misses sometimes, for example "who changed this repo recently?" can go to `search_issues`, and "show the newest issues" sometimes goes to `search_issues` too. It usually picks the right tool, but it sometimes adds made-up arguments (`chat.py` filters those out), forgets optional ones, and its wording can be off, so check numbers that matter. The system prompt (`ai_engine/prompts.py`) has a line that sends plain "latest issues" questions to `list_issues` and searches with words to `search_issues` with `sort=newest`. Without it the model called `search_issues` with an empty text, got an error and then invented an answer.
- Sometimes the model writes a tool call as plain text instead of making it, often with a tool name it invented (for example `list_pull_requests`). It happened in about half of my runs of "List the open pull requests in ...", and much less with other wording like "Are there any open pull requests in ...?". Asking again or rewording works. An extra sentence in the prompt did not help.
- Issue and branch lookups read at most 5 pages of 100 items. If nothing matches in that range, the result is empty, even if a match exists further on.
- GitHub's search is limited to 30 requests a minute with a token and 10 without. `search_issues` uses one search per call and `get_issue_counts` uses two. Code search has its own, lower limit (about 10 a minute), only looks at the default branch and works only with a token.
- First answer after starting Ollama is slow (about a minute) while the model loads into RAM.

## Troubleshooting

`chat.py` prints these messages itself. The ones that start with "GitHub" come back from the tools, and the model usually repeats them in its answer.

| Message | What it means and what to do |
|---|---|
| `Can't reach Ollama at http://localhost:11434. Is it running?` | Ollama is not started. Open the Ollama app, or run `ollama serve` in another terminal. `ollama list` shows whether it answers. |
| `Ollama returned an error: model '...' not found` | The model is not installed. Run `ollama pull llama3.2:3b` (the message prints the exact command). |
| `Ollama returned an error: ...` with other text | Ollama's own message is shown as it was sent, for example a model that does not support tools. Try the default model. |
| `Ollama took longer than 300 s to answer` | On a CPU the model can take a few minutes to load into RAM on the first question (about 3 minutes on my laptop). Ask again, raise `OLLAMA_TIMEOUT`, and close other heavy programs if it keeps happening. |
| `The model ... cannot call tools` | The model in `OLLAMA_MODEL` has no tool support. Use `llama3.2:3b` or another model that lists `tools` in `ollama show`. |
| `GitHub rejected the token (401)` | The token in `.env` is wrong, expired or was revoked. Create a new one and replace the line in `.env`. |
| `list_my_repos needs a GITHUB_TOKEN in the .env file.` | That tool only works with a token, see "GitHub token" above. |
| `GitHub rate limit reached` | 60 requests an hour without a token, 5000 with one. The message says when it resets, or how many seconds to wait. Add a token if you have none. |
| `GitHub's secondary rate limit was hit` | Too many requests in a short time, even with requests left for the hour. Wait the seconds the message gives, then ask again. |
| `GitHub refused the request (403)` | The token has no access to that repository, or lacks a permission. Check the token's repository access and permissions. |
| `Repository '...' was not found` | The name is misspelled, or the repo is private and the token cannot see it. |
| `Issue #N was not found in owner/repo` | There is no issue with that number. If the repo itself were missing the message would say so. |
| `Issue #N in owner/repo was deleted or moved` | GitHub answered 410 Gone, the issue was deleted or transferred to another repo. |
| `#N in owner/repo is a pull request, not an issue` | That number belongs to a pull request. |
| `Path 'x' was not found in owner/repo` | The file or folder does not exist. With a `ref` the branch, tag or commit name may be the wrong part. |
| `'x' looks like a binary file` or `is too large` | Only text files up to 1 MB can be read. |
| `GitHub rejected the request (422)` | The search text is not valid for GitHub, or the repository does not exist. |

After you edit `.env`, start `chat.py` again, the token is read when the program starts.

## License

MIT, see [LICENSE](LICENSE).

## Next

See the last section of `PROJECT_LEARNING_NOTES.md` for what I plan to do next.
