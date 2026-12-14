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

### Next task
Set up the Python project: activate `.venv`, upgrade pip, install the MCP SDK, and record dependencies in `requirements.txt`.
