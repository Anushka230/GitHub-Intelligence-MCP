import type {
  ChatData,
  CommitRow,
  ConversationDetail,
  AuthStatus,
  ConversationSummary,
  DeleteResult,
  ExecuteResult,
  Health,
  IssueCounts,
  IssueRow,
  IssueState,
  Meta,
  PullRequestRow,
  RepositoryDetails,
  RepositoryRow,
  ToolInfo,
} from "./types";

/** An error answer of the backend, or a problem reaching it. `code` is stable and meant for logic, `message` for people. */
export class ApiError extends Error {
  constructor(
    public code: string,
    message: string,
    public status: number,
    public requestId?: string,
    public details?: unknown,
    /** seconds to wait, from the Retry-After header of a 429 */
    public retryAfter?: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export const API_BASE: string = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");
const DEFAULT_TIMEOUT_MS = 30_000;
// a little more than the backend's CHAT_TIMEOUT (420 s), so the backend answers first with its own error
export const CHAT_TIMEOUT_MS = 440_000;

// ---- the API key (when the backend has API_KEY set) ----
// sessionStorage: gone when the tab closes, and not readable by other sites. It is never put in a URL.
const KEY_STORAGE = "github-intelligence.api-key";

export function getApiKey(): string | null {
  try {
    return sessionStorage.getItem(KEY_STORAGE);
  } catch {
    return null;
  }
}

export function setApiKey(key: string | null): void {
  try {
    if (key) sessionStorage.setItem(KEY_STORAGE, key);
    else sessionStorage.removeItem(KEY_STORAGE);
  } catch {
    /* storage blocked: the key then lives only until the page reloads */
  }
}

/** `hadKey`: a stored key was sent and refused, as opposed to no key being sent at all */
type Listener = (hadKey: boolean) => void;
const authListeners = new Set<Listener>();
/** Called when the backend refuses the key (401), so the app can ask for it again. Returns the unsubscribe function. */
export function onUnauthorized(listener: Listener): () => void {
  authListeners.add(listener);
  return () => authListeners.delete(listener);
}

export function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  body?: unknown;
  timeoutMs?: number;
  signal?: AbortSignal;
  /** return the body of a 503 health answer instead of throwing */
  allowDown?: boolean;
  /** send this key instead of the stored one (to try a key before keeping it) */
  key?: string;
}

interface Result<T> {
  data: T;
  meta: Meta;
}

function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

function headers(hasBody: boolean, keyOverride?: string): Record<string, string> | undefined {
  const result: Record<string, string> = {};
  if (hasBody) result["Content-Type"] = "application/json";
  const key = keyOverride ?? getApiKey();
  if (key) result["Authorization"] = `Bearer ${key}`;
  return Object.keys(result).length ? result : undefined;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<Result<T>> {
  const { method = "GET", body, timeoutMs = DEFAULT_TIMEOUT_MS, signal, allowDown = false } = options;
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  const onCallerAbort = () => controller.abort();
  signal?.addEventListener("abort", onCallerAbort);
  if (signal?.aborted) controller.abort();

  try {
    let response: Response;
    try {
      response = await fetch(`${API_BASE}/api/v1${path}`, {
        method,
        headers: headers(body !== undefined, options.key),
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: controller.signal,
      });
    } catch (error) {
      if (timedOut) throw new ApiError("client_timeout", `The backend did not answer within ${Math.round(timeoutMs / 1000)} seconds.`, 0);
      if (isAbort(error)) throw error;
      throw new ApiError("network_error", "Can't reach the backend. Is it running?", 0);
    }

    let payload: any;
    try {
      payload = await response.json();
    } catch {
      throw new ApiError("bad_response", `The backend sent an answer that is not JSON (HTTP ${response.status}).`, response.status);
    }
    if (payload?.success === true) return { data: payload.data as T, meta: payload.meta as Meta };
    if (allowDown && payload?.data?.status) return { data: payload.data as T, meta: payload.meta as Meta };
    const error = payload?.error;
    if (response.status === 401 && error?.code === "unauthorized") {
      const hadKey = getApiKey() !== null;
      setApiKey(null); // it is wrong or was changed
      authListeners.forEach((listener) => listener(hadKey));
    }
    const wait = Number(response.headers.get("Retry-After"));
    throw new ApiError(
      error?.code ?? "http_error",
      error?.message ?? `The backend answered with HTTP ${response.status}.`,
      response.status,
      payload?.meta?.request_id,
      error?.details,
      Number.isFinite(wait) && wait > 0 ? wait : undefined,
    );
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", onCallerAbort);
  }
}

const repoPath = (owner: string, repo: string) => `/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}`;

export const api = {
  // chat
  chat: (message: string, conversationId?: string, signal?: AbortSignal) =>
    request<ChatData>("/chat", { method: "POST", body: { message, conversation_id: conversationId }, timeoutMs: CHAT_TIMEOUT_MS, signal }),
  history: (limit = 30, offset = 0, signal?: AbortSignal) =>
    request<ConversationSummary[]>(`/chat/history${query({ limit, offset })}`, { signal }),
  conversation: (id: string, signal?: AbortSignal) => request<ConversationDetail>(`/chat/${id}`, { signal }),
  renameConversation: (id: string, title: string, signal?: AbortSignal) =>
    request<ConversationSummary>(`/chat/${id}`, { method: "PATCH", body: { title }, signal }),
  deleteConversation: (id: string, signal?: AbortSignal) => request<DeleteResult>(`/chat/${id}`, { method: "DELETE", signal }),

  // auth
  authStatus: (key?: string, signal?: AbortSignal) => request<AuthStatus>("/auth/status", { signal, key }),

  // repositories
  repositories: (owner: string, limit = 30, signal?: AbortSignal) =>
    request<RepositoryRow[]>(`/repositories${query({ owner, limit })}`, { signal }),
  repository: (owner: string, repo: string, signal?: AbortSignal) => request<RepositoryDetails>(repoPath(owner, repo), { signal }),
  issueCounts: (owner: string, repo: string, signal?: AbortSignal) =>
    request<IssueCounts>(`${repoPath(owner, repo)}/issues/counts`, { signal }),
  issues: (owner: string, repo: string, state: IssueState, limit = 10, signal?: AbortSignal) =>
    request<IssueRow[]>(`${repoPath(owner, repo)}/issues${query({ state, limit })}`, { signal }),
  pullRequests: (owner: string, repo: string, state: IssueState, limit = 10, signal?: AbortSignal) =>
    request<PullRequestRow[]>(`${repoPath(owner, repo)}/pull-requests${query({ state, limit })}`, { signal }),
  commits: (owner: string, repo: string, limit = 10, signal?: AbortSignal) =>
    request<CommitRow[]>(`${repoPath(owner, repo)}/commits${query({ limit })}`, { signal }),

  // MCP
  tools: (signal?: AbortSignal) => request<ToolInfo[]>("/mcp/tools", { signal }),
  executeTool: (name: string, args: Record<string, unknown>, signal?: AbortSignal) =>
    request<ExecuteResult>(`/mcp/tools/${encodeURIComponent(name)}/execute`, {
      method: "POST",
      body: { arguments: args },
      timeoutMs: 90_000,
      signal,
    }),

  // health (a down dependency is a 503 whose body still says why)
  health: (signal?: AbortSignal) => request<Health>("/health", { signal, allowDown: true, timeoutMs: 10_000 }),
  healthAi: (signal?: AbortSignal) => request<Health>("/health/ai", { signal, allowDown: true, timeoutMs: 20_000 }),
  healthMcp: (signal?: AbortSignal) => request<Health>("/health/mcp", { signal, allowDown: true, timeoutMs: 20_000 }),
};
