# Frontend architecture

`frontend/` is a single-page app (React 18, TypeScript, Vite, React Router) for the [backend API](../api-documentation/backend-api.md). It has no server-side part and no GitHub token: everything goes through `/api/v1` of the backend.

## Structure

```mermaid
flowchart TD
    browser["Browser"] --> app["App.tsx: router, top bar"]
    app --> status["StatusBar<br/>useHealth: /health, /health/ai, /health/mcp every 30 s"]
    app --> chat["ChatPage<br/>conversations, messages, tool cards"]
    app --> repos["RepositoriesPage → RepositoryPage<br/>list, details, issues, PRs, commits"]
    app --> tools["ToolsPage<br/>list and run MCP tools"]
    chat & repos & tools & status --> hooks["hooks/useAsync<br/>load, cancel, reload"]
    hooks --> client["api/client.ts<br/>one function per endpoint, envelope unwrapping, ApiError, timeouts"]
    chat --> client
    tools --> client
    client -->|"fetch /api/v1 (JSON)"| vite["Vite dev proxy or VITE_API_URL"] --> backend["FastAPI backend"]
```

| Folder | Content |
|---|---|
| `src/api/` | `types.ts` (response types), `client.ts` (the only place that calls `fetch`) |
| `src/hooks/` | `useAsync` (a request tied to its inputs, cancelled when they change), `useHealth` |
| `src/pages/` | `ChatPage`, `RepositoriesPage`, `RepositoryPage`, `ToolsPage` |
| `src/components/` | `StatusBar`, `ErrorBanner`, `ToolExecutionCard`, `Markdown`, `Spinner` |
| `src/__tests__/` | Vitest and Testing Library tests, `helpers.tsx` has the fake backend |

## Chat flow

```mermaid
sequenceDiagram
    participant U as User
    participant P as ChatPage
    participant C as api client
    participant B as Backend

    U->>P: types a question, Enter
    P->>P: shows the question and "Thinking... n s" with a Stop button
    P->>C: chat(message, conversationId?)
    C->>B: POST /api/v1/chat (timeout 440 s)
    alt answer
        B-->>C: {success, data: answer, tool_executions, metadata}
        C-->>P: data
        P->>P: shows the answer (Markdown, no HTML) and the tool cards
        P->>P: new conversation: go to /chat/{id} without loading it again, reload the list
    else error
        B-->>C: {success: false, error: {code, message}}
        C-->>P: ApiError
        P->>P: banner with message, hint, code and request id, question goes back into the box
    else Stop
        U->>P: Stop
        P->>C: abort the request
        P->>P: notice, question goes back into the box
    end
```

## Decisions

- **No state library.** Each page keeps its state locally. `useAsync` covers loading, error and reload, and cancels a request whose inputs changed (for example the issue state selector).
- **The client throws one error type.** `ApiError` has the stable `code`, the message for people and the request id. Network problems, timeouts and non-JSON answers become `ApiError` too (`network_error`, `client_timeout`, `bad_response`), so a page has one `catch`. A request the user cancelled throws the browser's `AbortError`, which pages ignore.
- **Health with a down dependency** is a 503 whose body still says why. The client returns that body for the three health endpoints, so the status bar can show the reason as a tooltip.
- **Answers are rendered with `react-markdown`**, which does not render raw HTML, and links get `rel="noopener noreferrer"`. Test data with `<script>`, `<img onerror>` and `javascript:` links checks this.
- **A question belongs to the conversation it was asked in.** If the user opens another conversation while the model works, the answer is not put into the wrong one, the history list is refreshed instead.
- **Stop** cancels the browser request only. The backend may still finish and store the answer, so it can appear in the history later (the notice says so).
- **Dev proxy.** In development Vite forwards `/api` to the backend, so the browser sees one origin and no CORS. A production build sets `VITE_API_URL`, and the backend's `CORS_ORIGINS` must list the site.
- **API key.** `AuthGate` asks `GET /auth/status` first. With no key needed it is invisible (the app is shown while the check runs, so the usual case does not wait). When a key is needed, a login form tries the key against `/auth/status` and keeps it in `sessionStorage` (gone when the tab closes, never in a URL). Every request sends it as a Bearer token. A 401 clears the stored key and returns to the login with a message, which is how a changed `API_KEY` shows up. Sign out clears it.
- **429.** The client keeps `Retry-After` on the `ApiError`, the banner says "Try again in N seconds" and the typed question stays in the box.
- **Rename and delete** live in the sidebar. Delete asks inline (a window dialog would be harder to test and to use with a keyboard); deleting the open conversation goes back to `/chat`; a 404 on delete counts as done.
- **Production.** The `web` service builds the app and nginx forwards `/api`, so `VITE_API_URL` stays empty and no CORS is needed.
- **Accessibility.** Landmarks and labels on every control, `aria-live` on the thread, `aria-current` on the open conversation, status pills readable by screen readers, focus outlines, reduced-motion spinner, light and dark theme from the system setting.

## Not done

No streaming of the answer, no user accounts (one shared API key), no pagination of the conversation list beyond the newest 50, no end-to-end browser test in CI.
