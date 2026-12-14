# Project Learning Notes: GitHub Intelligence MCP

A running log of what was built, what was learned, and what comes next.

## Architecture (beginner view)

```
You (chat) -> AI model (Ollama, local) -> MCP server (Python) -> GitHub API
                    ^___________________________|
                        results flow back
```

- **GitHub API**: GitHub's public data service; returns repos, commits, issues as JSON.
- **MCP server (Python)**: the core. MCP (Model Context Protocol) gives an AI a menu of "tools" it can call, e.g. `get_repo_summary`.
- **Ollama**: runs open-source AI models locally, free and offline.
- **Git + GitHub**: version history locally, backup and sharing online.
- **VS Code**: the editor.

## Environment

| Item | Value |
|---|---|
| OS | Windows 11, Intel i3 12th gen, 12 GB RAM |
| Project location | `E:\Dev\GitHub-Intelligence-MCP` (external drive) |
| Python | 3.10.1 (project virtual environment in `.venv`) |
| Git | 2.41.0 |
| VS Code | 1.150.0 |
| Ollama | 0.40.22 |
| Model | `llama3.2:3b` (2.0 GB, about 12.7 tokens/s on CPU) |
| Model storage | `E:\Dev\ollama-models` (outside the repo, never committed) |

## Session 1: Setup

### Work completed
- Checked installed software; identified E: ("Expansion", 1.86 TB free) as the external drive.
- Created the Git repository, added `.gitignore`, made the first commit, pushed to GitHub (`origin/main`).
- Created the Python virtual environment `.venv`.
- Installed Ollama and downloaded `llama3.2:3b`.
- Moved model storage from C: to E:.

### Concepts learned
- **Commit**: a saved snapshot of the project. **Push**: uploads commits to GitHub. `origin` is the nickname for the GitHub address; `-u` links local `main` to `origin/main`.
- **`.gitignore`**: files Git should skip (`.venv/`, `__pycache__/`, secrets).
- **Virtual environment**: a private copy of Python and packages for one project.
- **Environment variable**: a Windows setting programs can read, e.g. `OLLAMA_MODELS`.
- **Ollama**: a background service on `http://localhost:11434` that runs models.

### Commands used
| Command | Purpose |
|---|---|
| `git log --oneline` | List commits |
| `git remote -v` | Show the GitHub address behind `origin` |
| `.venv/Scripts/python --version` | Check the virtual environment's Python |
| `[Environment]::SetEnvironmentVariable("OLLAMA_MODELS", "E:\Dev\ollama-models", "User")` | Tell Ollama where to store models |
| `irm https://ollama.com/install.ps1 \| iex` | Official Ollama installer |
| `ollama pull llama3.2:3b` | Download the model |
| `ollama list` | Show downloaded models |
| `ollama run llama3.2:3b "..."` | Send the model a prompt |
| `robocopy <src> <dst> /E /MOVE` | Move a folder tree between drives |

### Issues solved
- **C: had only 6.6 GB free.** Ollama stores models on C: by default. Set `OLLAMA_MODELS` to a folder on E:.
- **The setting was ignored at first.** The Ollama service had started before the variable was visible to it, so the download went to C:. Fix: stop Ollama, move the files with robocopy (exit code 1 means "copied OK"), restart Ollama, confirm with `ollama list`.
- **First commit message was `"..."`.** Not descriptive. From now on, messages say what changed.

## Session 2: Python dependencies

### Work completed
- Verified `.venv` works (Python 3.10.1) and upgraded pip to 26.3.1 inside it.
- Installed `mcp` 2.3.0 and `httpx` 0.29.0 (plus about 30 helper packages) into `.venv`.
- Verified with `import mcp, httpx` and `pip check` (no broken requirements).
- Added `requirements.txt` listing the two packages we chose.

### Concepts learned
- **Activation** only lasts for one terminal window; `python -m pip` always uses the pip that matches that Python.
- **requirements.txt** lists the packages a project needs, so `pip install -r requirements.txt` rebuilds the setup. We list only direct dependencies; pip resolves the rest.
- **mcp**: the official MCP Python SDK. **httpx**: HTTP client we will use to call the GitHub API.

### Commands used
| Command | Purpose |
|---|---|
| `.venv\Scripts\Activate.ps1` | Activate the virtual environment |
| `.venv\Scripts\python.exe -m pip install --upgrade pip` | Upgrade pip inside the venv |
| `.venv\Scripts\python.exe -m pip install mcp httpx` | Install the dependencies |
| `.venv\Scripts\python.exe -m pip check` | Check for dependency conflicts |
| `pip install -r requirements.txt` | Recreate the setup from the file |

### Issues solved
- `pip --version` showed the system pip on C:, not the venv's. Fix: use `python -m pip`.
- Warning about `~ip-21.2.4.dist-info`: leftover folders from an interrupted pip upgrade. Deleted them from `.venv`.

## Session 3: First MCP server

### Work completed
- Created `server.py`: an MCP server named `github-intelligence` with one tool, `hello`.
- Tested it with the SDK's own client: it started the server over stdio, listed the tool and called it successfully.

### Concepts learned
- **Tool**: a Python function the AI can call. The function name, type hints and docstring become the description the AI reads.
- **stdio transport**: the AI app launches the server and talks to it through standard input/output. Running the file by hand looks like it hangs because it waits for a client.
- **mcp 2.x change**: `FastMCP` was renamed `MCPServer` (`from mcp.server.mcpserver import MCPServer`). Most tutorials still show the old name, so check the installed API first.
- `if __name__ == "__main__":` runs code only when the file is executed directly.

### Commands used
| Command | Purpose |
|---|---|
| `python -c "import inspect ..."` | Inspect an installed library's real API |
| `.venv\Scripts\python.exe server.py` | Start the server (waits for a client) |

### Issues solved
- Tutorial code used `FastMCP`, which no longer exists in mcp 2.x. Fix: read the installed package and the error message, then use `MCPServer`.

## Session 4: First real tool (`get_repo_summary`)

### Work completed
- Added `github_client.py`: an async helper that calls `GET /repos/{owner}/{repo}` on the GitHub API with `httpx` and returns a cleaned-up summary.
- Added the `get_repo_summary` tool to `server.py`.
- Handled errors: 404 (not found), 403/429 (rate limit), network failures, unexpected statuses.
- Tested through the MCP client with a real repo (`modelcontextprotocol/python-sdk`) and a non-existent one.

### Concepts learned
- **async/await**: a function can wait on the network without freezing the program.
- **HTTP status codes**: 200 OK, 404 not found, 403/429 blocked or rate-limited.
- **Rate limit**: 60 unauthenticated requests per hour; an optional `GITHUB_TOKEN` environment variable raises it to 5000.
- **Expected vs crash errors in MCP**: only `ToolError` shows its message to the AI. Any other exception is hidden behind "Error executing tool ...". I first used `ValueError` and the AI would have seen no useful message.
- **Separating concerns**: network code lives in `github_client.py`, the MCP wrapper in `server.py`, so each is easier to test.

### Commands used
| Command | Purpose |
|---|---|
| `python -c "import inspect; ..."` | Read the installed SDK's source and signatures |
| a small `Client(StdioServerParameters(...))` script | Start the server like an AI app would and call its tools |

### Issues solved
- Error messages were generic (`Error executing tool get_repo_summary`). Fix: raise `ToolError` instead of `ValueError`.

## Session 5: Automated tests

### Work completed
- Installed `pytest` and added `requirements-dev.txt` (includes `requirements.txt`) and `pytest.ini`.
- Wrote 11 tests in `tests/test_github_client.py` covering success, missing license, URL, 404, 403 (rate limit vs refusal), 429, 500, network failure and the optional `GITHUB_TOKEN`.
- Proved the tests can fail: deliberately broke the 404 check, saw exactly one test fail, restored the file with `git checkout`.

### Concepts learned
- **Unit test**: a small function that checks one behavior and passes or fails.
- **Mock**: a stand-in for something slow or unreliable. `httpx.MockTransport` plays the part of GitHub, so tests need no internet and ignore rate limits.
- **monkeypatch**: pytest's way to swap something out for one test only and undo it afterwards.
- **Checking a test can fail**: a test that cannot fail proves nothing.
- **Dev dependencies**: tools only needed for development live in `requirements-dev.txt`.

### Commands used
| Command | Purpose |
|---|---|
| `pip install -r requirements-dev.txt` | Install runtime and development packages |
| `python -m pytest -v` | Run all tests with one line per test |
| `git checkout -- <file>` | Discard uncommitted changes to a file (restores the last commit) |

### Issues solved
- None this session; the tests passed first time, so we verified them by breaking the code on purpose.

## Session 6: `list_open_issues` tool

### Work completed
- Refactored `github_client.py`: moved the shared error handling (404, rate limits, network failures) into one helper, `_get_json`. The original 11 tests still passed, proving behavior did not change.
- Added `list_open_issues(owner, repo, limit=10)` to `github_client.py` and as an MCP tool in `server.py`.
- Wrote 14 tests in `tests/test_list_open_issues.py` (25 tests total).
- Tried the tool live over MCP against a real repository.

### Concepts learned
- **Refactoring**: reorganizing code without changing behavior; tests are the safety net.
- **DRY (don't repeat yourself)**: one shared error-handling helper instead of copies in every function.
- **Pull requests appear in GitHub's issues endpoint**: they carry a `pull_request` key and must be filtered out. Fetching a full page (100) before filtering stops PRs from crowding out real issues when `limit` is small.
- **Input validation**: `limit` must be 1 to 30, checked before any network call.
- **Parametrized tests**: `@pytest.mark.parametrize` runs one test with several inputs.
- **Docstrings are part of the product**: the AI reads them to decide when and how to call a tool, so they must be accurate (I corrected "newest activity first" to "most recently created first").

### Commands used
| Command | Purpose |
|---|---|
| `python -m pytest -q` | Run all tests quietly |
| `python -X utf8 script.py` | Force UTF-8 output on Windows (the `-I` isolated flag ignores `PYTHONIOENCODING`) |

### Issues solved
- My own test script crashed printing an emoji from a real issue title (Windows console cp1252 encoding). Not a server bug; fixed with `-X utf8`.
- Proved the new tests can fail by removing the PR filter on purpose: exactly the two PR tests failed.

### Next task
Connect the MCP server to the local Ollama model, so a chat program can let `llama3.2:3b` call these tools. Start with a small script (`chat.py`) that sends a question to Ollama along with the tool list.
