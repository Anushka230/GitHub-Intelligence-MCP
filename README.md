# GitHub Intelligence MCP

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
| `list_open_issues(owner, repo, limit=10)` | open issues (pull requests left out), newest first, `limit` from 1 to 30 |
| `hello(name)` | just checks that the server is running |

All tools only read data. Errors (repo not found, rate limit, no connection) come back as a readable message instead of a crash.

## Setup

Tested on Windows 11 with 12 GB of RAM, no GPU. Needs Python 3.10 or newer and [Ollama](https://ollama.com).

```powershell
git clone https://github.com/Anushka230/GitHub-Intelligence-MCP.git
cd GitHub-Intelligence-MCP

python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

ollama pull llama3.2:3b
```

### GitHub token (optional)

Without a token GitHub allows 60 requests an hour, which is enough to try it. With a token it is 5000 an hour and the tools can also see your private repos.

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
| `github_client.py` | calls the GitHub API, handles errors and pagination |
| `chat.py` | connects the Ollama model to the tools |
| `tests/` | pytest tests |
| `learning/` | seven small scripts I wrote to learn the GitHub REST API before using it in the server |
| `PROJECT_LEARNING_NOTES.md` | what I did and learned each session |

## Limits

- `llama3.2:3b` is small. It usually picks the right tool, but it sometimes adds made-up arguments (`chat.py` filters those out) and its wording can be off, so check numbers that matter.
- `list_open_issues` reads at most 5 pages of 100 items. On a repo where those are all pull requests it can return fewer issues than asked for.
- First answer after starting Ollama is slow (about a minute) while the model loads into RAM.

## Next

More tools (recent commits, contributors, search) and tests for `chat.py`.
