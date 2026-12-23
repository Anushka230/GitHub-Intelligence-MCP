import type {
  ChatData,
  CommitRow,
  ConversationDetail,
  ConversationSummary,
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
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export const API_BASE: string = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");
const DEFAULT_TIMEOUT_MS = 30_000;
// a little more than the backend's CHAT_TIMEOUT (420 s), so the backend answers first with its own error
export const CHAT_TIMEOUT_MS = 440_000;

export function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

interface RequestOptions {
  method?: "GET" | "POST";
  body?: unknown;
  timeoutMs?: number;
  signal?: AbortSignal;
  /** return the body of a 503 health answer instead of throwing */
  allowDown?: boolean;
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
        headers: body === undefined ? undefined : { "Content-Type": "application/json" },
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
    throw new ApiError(
      error?.code ?? "http_error",
      error?.message ?? `The backend answered with HTTP ${response.status}.`,
      response.status,
      payload?.meta?.request_id,
      error?.details,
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
