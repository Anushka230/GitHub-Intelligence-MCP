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
| `get_repo_summary(owner, repo)` | description, language, stars, forks, open issues, license, topics, last push |
| `list_open_issues(owner, repo, limit=10)` | open issues (pull requests left out), newest first, `limit` 1 to 30 |
| `list_recent_commits(owner, repo, limit=10)` | latest commits with short hash, message, author and date, `limit` 1 to 30 |
| `list_branches(owner, repo, limit=30, search=None)` | branches by name, `search` finds names containing some text, follows pages, `limit` 1 to 100 |
| `search_issues(owner, repo, query, state="open", limit=10, sort="best_match")` | searches the issues of one repo, `state` is open, closed or all, `sort` is best_match, newest or updated |
| `list_my_repos(limit=30, include_private=False)` | the repos owned by the token's account, needs a token |
| `hello(name)` | just checks that the server is running |

All tools only read data. Errors (repo not found, rate limit, no connection, bad input) come back as a readable message instead of a crash.

Two things are checked on purpose:
- `search_issues` always searches the repo you named. Filters like `repo:`, `org:`, `user:` or `is:` inside the search text are refused, so a search can't be pointed somewhere else.
- `list_my_repos` leaves private repos out unless `include_private` is a real `true`. Text like `"yes"` is refused.

## Setup

Tested on Windows 11 with 12 GB of RAM, no GPU. Needs Python 3.10 or newer and [Ollama](https://ollama.com).

```powershell
git clone https://github.com/Anushka230/GitHub-Intelligence-MCP.git
cd GitHub-Intelligence-MCP

python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt

ollama pull llama3.2:3b
```

- The pip upgrade line is optional. A new virtual environment ships an old pip and prints a harmless "newer version available" warning.
- If PowerShell refuses to run `activate` ("running scripts is disabled"), run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once and try again. You can also skip activating and call `.venv\Scripts\python.exe` directly.

### GitHub token (optional)

Without a token GitHub allows 60 requests an hour, which is enough to try it. With a token it is 5000 an hour. `list_my_repos` only works with a token. A token can also read your private repos, so the other tools will work on a private repo if you ask about it.

1. On GitHub go to Settings, Developer settings, Personal access tokens, Fine-grained tokens.
2. Give it read-only access to Contents, Issues and Pull requests.
3. Copy `.env.example` to `.env` and put the token in it:

```
GITHUB_TOKEN=github_pat_...
```

`.env` is in `.gitignore`, so it never gets committed.

## Running it

Chat with the model (Ollama has to be running):

```powershell
python chat.py                                   # interactive, empty line to quit
python chat.py "How many stars does modelcontextprotocol/python-sdk have?"
```

Things that worked for me:
- "What were the last 3 commits in Anushka230/GitHub-Intelligence-MCP?"
- "Is there a branch with startup-cost in its name in modelcontextprotocol/python-sdk?"
- "How many open issues in modelcontextprotocol/python-sdk mention timeout? Show me the newest two."
- "List my 5 most recently updated repositories." (needs a token)

`chat.py` starts `server.py` itself. The server can also be used by any other MCP client, it speaks MCP over stdio.

Tests:

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

The tests use fake GitHub responses, so they don't need internet or a token.

## What's in the repo

| Path | Purpose |
|---|---|
| `server.py` | the MCP server and its tools |
| `github_client.py` | calls the GitHub API, handles errors, pagination and input checks |
| `chat.py` | connects the Ollama model to the tools |
| `tests/` | pytest tests |
| `learning/` | seven small scripts I wrote to learn the GitHub REST API before using it in the server |
| `mcp_learning/` | a tiny calculator MCP server and clients, over stdio and over HTTP, plus a script that sends the raw messages |
| `.env.example` | template for the `.env` file |
| `PROJECT_LEARNING_NOTES.md` | what I did and learned each session |

## Limits

- `llama3.2:3b` is small. It usually picks the right tool, but it sometimes adds made-up arguments (`chat.py` filters those out), forgets optional ones, and its wording can be off, so check numbers that matter. `chat.py` has a line in its prompt telling it to use `sort=newest` for "latest" questions, because without it the model ignored that option.
- Issue and branch lookups read at most 5 pages of 100 items. If nothing matches in that range, the result is empty, even if a match exists further on.
- GitHub's search is limited to 30 requests a minute.
- First answer after starting Ollama is slow (about a minute) while the model loads into RAM.

## Next

Tests for `chat.py`, and cleaning up the repeated helpers in the test files.
