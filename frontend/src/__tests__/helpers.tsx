import { render } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { vi } from "vitest";
import { App } from "../App";

export const META = { request_id: "req-123", total: null, limit: null, offset: null };

export function ok(data: unknown, meta: Record<string, unknown> = {}, status = 200): Response {
  return new Response(JSON.stringify({ success: true, data, meta: { ...META, ...meta } }), { status, headers: { "Content-Type": "application/json" } });
}

export function fail(status: number, code: string, message: string, details: unknown = null): Response {
  return new Response(JSON.stringify({ success: false, error: { code, message, details }, meta: META }), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

export interface Call {
  method: string;
  path: string;
  params: URLSearchParams;
  body: any;
  headers: Headers;
}

type Handler = (call: Call) => Response | Promise<Response> | undefined | "never";

/** Replaces fetch. The handler gets each request, returns a Response, "never" (a request that hangs until aborted) or nothing (404). */
export function mockFetch(handler: Handler) {
  const calls: Call[] = [];
  const fn = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    const call: Call = {
      method: init?.method ?? "GET",
      path: url.pathname.replace(/^\/api\/v1/, ""),
      params: url.searchParams,
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
      headers: new Headers(init?.headers),
    };
    calls.push(call);
    if (init?.signal?.aborted) return Promise.reject(new DOMException("Aborted", "AbortError"));
    const result = handler(call);
    if (result === "never") {
      return new Promise<Response>((_, reject) => {
        init?.signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
      });
    }
    return Promise.resolve(result ?? fail(404, "not_found", "That address does not exist."));
  });
  vi.stubGlobal("fetch", fn);
  return { calls, fn };
}

export const HEALTH_OK: Record<string, unknown> = {
  "/health": { status: "ok", version: "0.1.0" },
  "/health/ai": { status: "ok", model: "llama3.2:3b" },
  "/health/mcp": { status: "ok", tool_count: 21 },
};

/** Answers the health checks and the conversation list, everything else goes to `handler`. */
export function mockBackend(handler: Handler = () => undefined, conversations: unknown[] = []) {
  return mockFetch((call) => {
    if (call.path in HEALTH_OK) return ok(HEALTH_OK[call.path]);
    if (call.path === "/auth/status") return ok({ auth_required: false, authenticated: true });
    if (call.path === "/chat/history") return ok(conversations, { total: conversations.length });
    return handler(call);
  });
}

function LocationProbe() {
  return <div data-testid="location">{useLocation().pathname}</div>;
}

export function renderApp(path = "/") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
      <LocationProbe />
    </MemoryRouter>,
  );
}

export const ANSWER = {
  conversation_id: "11111111-1111-1111-1111-111111111111",
  message_id: 2,
  answer: "**147** open issues.",
  tools_used: ["get_issue_counts"],
  tool_executions: [
    { tool: "get_issue_counts", arguments: { owner: "o", repo: "r" }, status: "ok", result_text: "open: 147", duration_ms: 350 },
  ],
  metadata: { model: "llama3.2:3b", rounds: 2, stopped_reason: "answered", prompt_tokens: 100, completion_tokens: 20, duration_ms: 4200 },
};
