import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, isAbort } from "../api/client";
import { fail, mockFetch, ok } from "./helpers";

afterEach(() => vi.unstubAllGlobals());

describe("api client", () => {
  it("returns data and meta of a successful answer", async () => {
    mockFetch(() => ok([{ id: "a" }], { total: 5, limit: 2, offset: 0 }));

    const result = await api.history(2, 0);

    expect(result.data).toEqual([{ id: "a" }]);
    expect(result.meta).toMatchObject({ request_id: "req-123", total: 5 });
  });

  it("builds the paths and the query strings", async () => {
    const { calls } = mockFetch(() => ok([]));

    await api.issues("octo cat", "demo/x", "closed", 5);
    await api.pullRequests("o", "r", "all", 20);
    await api.commits("o", "r", 3);
    await api.repositories("o", 10);

    expect(calls.map((c) => c.path + "?" + c.params.toString())).toEqual([
      "/repositories/octo%20cat/demo%2Fx/issues?state=closed&limit=5",
      "/repositories/o/r/pull-requests?state=all&limit=20",
      "/repositories/o/r/commits?limit=3",
      "/repositories?owner=o&limit=10",
    ]);
  });

  it("sends the chat message and the conversation id as JSON, and leaves the id out for a new chat", async () => {
    const { calls, fn } = mockFetch(() => ok({}));

    await api.chat("hi", "abc");
    await api.chat("again");

    expect(calls[0]).toMatchObject({ method: "POST", path: "/chat", body: { message: "hi", conversation_id: "abc" } });
    expect(calls[1].body).toEqual({ message: "again" });
    expect((fn.mock.calls[0][1] as RequestInit).headers).toEqual({ "Content-Type": "application/json" });
  });

  it("sends tool arguments wrapped in 'arguments'", async () => {
    const { calls } = mockFetch(() => ok({}));

    await api.executeTool("list_issues", { owner: "o" });

    expect(calls[0]).toMatchObject({ method: "POST", path: "/mcp/tools/list_issues/execute", body: { arguments: { owner: "o" } } });
  });

  it("turns an error answer into an ApiError with code, status and request id", async () => {
    mockFetch(() => fail(404, "github_not_found", "Repository 'a/b' was not found.", [{ field: "x" }]));

    const error = await api.repository("a", "b").catch((e) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ code: "github_not_found", status: 404, requestId: "req-123", message: "Repository 'a/b' was not found.", details: [{ field: "x" }] });
  });

  it("explains an unreachable backend", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new TypeError("Failed to fetch"))));

    const error = await api.tools().catch((e) => e);

    expect(error).toMatchObject({ code: "network_error", status: 0 });
    expect(error.message).toMatch(/Can't reach the backend/);
  });

  it("explains an answer that is not JSON", async () => {
    mockFetch(() => new Response("<html>Bad gateway</html>", { status: 502 }));

    const error = await api.tools().catch((e) => e);

    expect(error).toMatchObject({ code: "bad_response", status: 502 });
  });

  it("falls back to the HTTP status when an error has no body fields", async () => {
    mockFetch(() => new Response(JSON.stringify({ success: false }), { status: 500 }));

    const error = await api.tools().catch((e) => e);

    expect(error).toMatchObject({ code: "http_error", status: 500 });
    expect(error.message).toMatch(/HTTP 500/);
  });

  it("gives up after the timeout of a request", async () => {
    vi.useFakeTimers();
    mockFetch(() => "never");

    const pending = api.health().catch((e) => e);
    await vi.advanceTimersByTimeAsync(10_001);
    const error = await pending;

    expect(error).toMatchObject({ code: "client_timeout" });
  });

  it("lets the caller cancel a request, and that is not an ApiError", async () => {
    mockFetch(() => "never");
    const controller = new AbortController();

    const pending = api.chat("hi", undefined, controller.signal).catch((e) => e);
    controller.abort();
    const error = await pending;

    expect(isAbort(error)).toBe(true);
    expect(error).not.toBeInstanceOf(ApiError);
  });

  it("does not even start a request that was cancelled already", async () => {
    mockFetch(() => ok({}));
    const controller = new AbortController();
    controller.abort();

    const error = await api.tools(controller.signal).catch((e) => e);

    expect(isAbort(error)).toBe(true);
  });

  it("returns the body of a 503 health answer instead of throwing", async () => {
    mockFetch(() => new Response(JSON.stringify({ success: false, data: { status: "down", detail: "Ollama did not answer in time." }, meta: {} }), { status: 503 }));

    const result = await api.healthAi();

    expect(result.data).toEqual({ status: "down", detail: "Ollama did not answer in time." });
  });

  it("still throws for a health request that failed in another way", async () => {
    mockFetch(() => fail(500, "internal_error", "Something went wrong on the server."));

    await expect(api.health()).rejects.toMatchObject({ code: "internal_error" });
  });
});
