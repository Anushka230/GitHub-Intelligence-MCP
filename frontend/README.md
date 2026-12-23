# GitHub Intelligence frontend

React 18 + TypeScript + Vite. Talks to the FastAPI backend in `../backend`. Architecture: [docs/architecture/frontend.md](../docs/architecture/frontend.md).

## Run it

Needs Node 20 or newer. In three terminals (or two, if Ollama already runs):

```bash
ollama serve                                   # the local model
uvicorn backend.main:app --port 8000           # from the repository root
cd frontend && npm install && npm run dev      # http://localhost:5173
```

In development Vite forwards `/api` to `http://localhost:8000` (change with `VITE_PROXY_TARGET`), so there is no CORS to configure.

## Scripts

| Command | |
|---|---|
| `npm run dev` | development server with hot reload |
| `npm test` | all tests once (Vitest, jsdom, the backend is faked) |
| `npm run typecheck` | TypeScript without emitting |
| `npm run build` | type check and production build into `dist/` |
| `npm run preview` | serve the production build |

## Production build

```bash
VITE_API_URL=https://api.example.com npm run build
```

The backend must list the site in `CORS_ORIGINS`. `dist/` is plain static files.

## Pages

| Address | |
|---|---|
| `/chat`, `/chat/:id` | ask the assistant, conversation list, tools used per answer |
| `/repositories?owner=...` | repositories of a user or organization, or type `owner/repo` to open one |
| `/repositories/:owner/:repo` | details, issue counts, tabs for issues, pull requests and commits |
| `/tools` | the MCP tools with their arguments, run one directly |

The top bar shows whether the backend, the AI model and the GitHub tool server are reachable.
