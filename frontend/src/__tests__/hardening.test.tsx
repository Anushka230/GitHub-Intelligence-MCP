import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { ApiError, api, getApiKey, setApiKey } from "../api/client";
import { HEALTH_OK, META, fail, mockBackend, mockFetch, ok, renderApp } from "./helpers";

const KEY = "k".repeat(32);
const unauthorized = () => fail(401, "unauthorized", "A valid API key is required.");

/** A backend that wants KEY: everything but /health and /auth/status answers 401 without it. */
function lockedBackend(handler: Parameters<typeof mockFetch>[0] = () => undefined) {
  return mockFetch((call) => {
    if (call.path === "/health") return ok(HEALTH_OK["/health"]);
    const sent = call.headers.get("Authorization");
    if (call.path === "/auth/status") return ok({ auth_required: true, authenticated: sent === `Bearer ${KEY}` });
    if (sent !== `Bearer ${KEY}`) return unauthorized();
    if (call.path in HEALTH_OK) return ok(HEALTH_OK[call.path]);
    if (call.path === "/chat/history") return ok([], { total: 0 });
    return handler(call);
  });
}

describe("api key", () => {
  it("sends no Authorization header when there is no key", async () => {
    const { calls } = mockFetch(() => ok([]));
    await api.history();
    expect(calls[0].headers.has("Authorization")).toBe(false);
  });

  it("sends the stored key as a Bearer token, also on POST with a body", async () => {
    setApiKey(KEY);
    const { calls } = mockFetch(() => ok({}));
    await api.history();
    await api.chat("hi");
    expect(calls.map((c) => c.headers.get("Authorization"))).toEqual([`Bearer ${KEY}`, `Bearer ${KEY}`]);
    expect(calls[1].headers.get("Content-Type")).toBe("application/json");
  });

  it("never puts the key into the address", async () => {
    setApiKey(KEY);
    const { fn } = mockFetch(() => ok([]));
    await api.history();
    await api.authStatus();
    expect(fn.mock.calls.every(([url]) => !String(url).includes(KEY))).toBe(true);
  });

  it("can try a key before it is stored", async () => {
    const { calls } = mockFetch(() => ok({ auth_required: true, authenticated: true }));
    await api.authStatus("candidate-key-123456");
    expect(calls[0].headers.get("Authorization")).toBe("Bearer candidate-key-123456");
    expect(getApiKey()).toBeNull();
  });

  it("forgets a key the backend refuses", async () => {
    setApiKey("old-key-old-key-old-key");
    mockFetch(() => unauthorized());
    await expect(api.history()).rejects.toMatchObject({ code: "unauthorized", status: 401 });
    expect(getApiKey()).toBeNull();
  });
});

describe("rate limit answers", () => {
  it("keeps the Retry-After seconds of a 429", async () => {
    mockFetch(
      () =>
        new Response(JSON.stringify({ success: false, error: { code: "rate_limited", message: "Too many requests. Slow down." }, meta: META }), {
          status: 429,
          headers: { "Content-Type": "application/json", "Retry-After": "17" },
        }),
    );
    const error = (await api.history().catch((e) => e)) as ApiError;
    expect(error).toMatchObject({ code: "rate_limited", status: 429, retryAfter: 17 });
  });

  it("has no retryAfter when the header is missing", async () => {
    mockFetch(() => fail(500, "internal_error", "Something went wrong on the server."));
    expect(((await api.history().catch((e) => e)) as ApiError).retryAfter).toBeUndefined();
  });

  it("tells the user how long to wait", async () => {
    mockBackend((call) =>
      call.path === "/chat"
        ? new Response(JSON.stringify({ success: false, error: { code: "rate_limited", message: "Too many requests. Slow down." }, meta: META }), {
            status: 429,
            headers: { "Content-Type": "application/json", "Retry-After": "42" },
          })
        : undefined,
    );
    renderApp("/chat");
    await userEvent.type(screen.getByRole("textbox", { name: "Your question" }), "hello");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Too many requests. Slow down.");
    expect(alert).toHaveTextContent("Try again in 42 seconds");
    expect(screen.getByRole("textbox", { name: "Your question" })).toHaveValue("hello"); // the question is not lost
  });
});

describe("login", () => {
  it("shows the app without any login when the backend needs no key", async () => {
    mockBackend();
    renderApp("/chat");
    expect(await screen.findByRole("button", { name: "+ New chat" })).toBeInTheDocument();
    expect(screen.queryByLabelText("API key")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();
  });

  it("asks for the key, rejects a wrong one and accepts the right one", async () => {
    lockedBackend();
    renderApp("/chat");

    const field = await screen.findByLabelText("API key");
    expect(field).toHaveAttribute("type", "password");
    await userEvent.type(field, "wrong-key-wrong-key-wrong");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That key is not right.");
    expect(getApiKey()).toBeNull();

    await userEvent.clear(field);
    await userEvent.type(field, KEY);
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("button", { name: "+ New chat" })).toBeInTheDocument();
    expect(getApiKey()).toBe(KEY);
    expect(screen.queryByLabelText("API key")).not.toBeInTheDocument();
  });

  it("keeps the user signed in with a stored key and lets them sign out", async () => {
    setApiKey(KEY);
    lockedBackend();
    renderApp("/chat");

    expect(await screen.findByRole("button", { name: "+ New chat" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));

    expect(await screen.findByLabelText("API key")).toBeInTheDocument();
    expect(getApiKey()).toBeNull();
  });

  it("goes back to the login when the key stops working", async () => {
    setApiKey(KEY);
    let valid = true;
    mockFetch((call) => {
      if (call.path === "/auth/status") return ok({ auth_required: true, authenticated: valid });
      if (!valid) return unauthorized();
      if (call.path in HEALTH_OK) return ok(HEALTH_OK[call.path]);
      if (call.path === "/chat/history") return ok([], { total: 0 });
      if (call.path === "/chat") {
        valid = false; // the operator changed API_KEY meanwhile
        return unauthorized();
      }
    });
    renderApp("/chat");
    await userEvent.type(await screen.findByRole("textbox", { name: "Your question" }), "hello");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByLabelText("API key")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("did not accept the saved key");
  });

  it("shows the wait when too many wrong keys were tried", async () => {
    mockFetch((call) =>
      call.path === "/auth/status" && call.headers.has("Authorization")
        ? new Response(JSON.stringify({ success: false, error: { code: "too_many_failed_attempts", message: "Too many wrong API keys. Try again later." }, meta: META }), {
            status: 429,
            headers: { "Content-Type": "application/json", "Retry-After": "30" },
          })
        : call.path === "/auth/status"
          ? ok({ auth_required: true, authenticated: false })
          : undefined,
    );
    renderApp("/chat");
    await userEvent.type(await screen.findByLabelText("API key"), "some-key-some-key-some");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Too many wrong API keys");
    expect(alert).toHaveTextContent("Try again in 30 seconds");
  });

  it("does not block the app when the auth check itself can't be reached", async () => {
    mockFetch((call) => (call.path === "/auth/status" ? fail(404, "not_found", "no") : call.path === "/chat/history" ? ok([]) : undefined));
    renderApp("/chat");
    expect(await screen.findByRole("button", { name: "+ New chat" })).toBeInTheDocument();
  });

  it("disables Sign in for an empty key", async () => {
    lockedBackend();
    renderApp("/chat");
    expect(await screen.findByRole("button", { name: "Sign in" })).toBeDisabled();
  });
});

const A = { id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", title: "First chat", created_at: "2026-12-23T10:00:00Z", updated_at: "2026-12-23T10:05:00Z", message_count: 2 };
const B = { ...A, id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb", title: "Second chat" };
const DETAIL = (c: typeof A) => ({ ...c, messages: [] });

describe("rename and delete in the sidebar", () => {
  it("renames a conversation and refreshes the list", async () => {
    let title = A.title;
    // the list answers with the current title, so the refresh after the rename shows the new one
    mockFetch((call) => {
      if (call.path in HEALTH_OK) return ok(HEALTH_OK[call.path]);
      if (call.path === "/auth/status") return ok({ auth_required: false, authenticated: true });
      if (call.path === "/chat/history") return ok([{ ...A, title }], { total: 1 });
      if (call.method === "PATCH") {
        title = call.body.title;
        return ok({ ...A, title });
      }
    });
    renderApp("/chat");

    await userEvent.click(await screen.findByRole("button", { name: "Rename First chat" }));
    const field = screen.getByRole("textbox", { name: "New title" });
    expect(field).toHaveValue("First chat");
    await userEvent.clear(field);
    await userEvent.type(field, "Renamed chat{Enter}");

    expect(await screen.findByRole("link", { name: /Renamed chat/ })).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "New title" })).not.toBeInTheDocument();
  });

  it("sends the new title to the right conversation", async () => {
    const { calls } = mockBackend((call) => (call.method === "PATCH" ? ok({ ...B, title: "X" }) : undefined), [A, B]);
    renderApp("/chat");

    await userEvent.click(await screen.findByRole("button", { name: "Rename Second chat" }));
    await userEvent.clear(screen.getByRole("textbox", { name: "New title" }));
    await userEvent.type(screen.getByRole("textbox", { name: "New title" }), "  X  ");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    const patch = calls.find((c) => c.method === "PATCH")!;
    expect(patch.path).toBe(`/chat/${B.id}`);
    expect(patch.body).toEqual({ title: "X" });
  });

  it("does nothing for an unchanged or blank title, and Escape cancels", async () => {
    const { calls } = mockBackend(() => undefined, [A]);
    renderApp("/chat");

    await userEvent.click(await screen.findByRole("button", { name: "Rename First chat" }));
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(calls.some((c) => c.method === "PATCH")).toBe(false);

    await userEvent.click(await screen.findByRole("button", { name: "Rename First chat" }));
    await userEvent.type(screen.getByRole("textbox", { name: "New title" }), "{Escape}");
    expect(screen.queryByRole("textbox", { name: "New title" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.method === "PATCH")).toBe(false);

    await userEvent.click(screen.getByRole("button", { name: "Rename First chat" }));
    await userEvent.clear(screen.getByRole("textbox", { name: "New title" }));
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("shows why a rename failed and keeps the field open", async () => {
    mockBackend((call) => (call.method === "PATCH" ? fail(422, "validation_error", "The request is not valid.") : undefined), [A]);
    renderApp("/chat");

    await userEvent.click(await screen.findByRole("button", { name: "Rename First chat" }));
    await userEvent.type(screen.getByRole("textbox", { name: "New title" }), " more");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("The request is not valid.");
    expect(screen.getByRole("textbox", { name: "New title" })).toBeInTheDocument();
  });

  it("asks before deleting, and Keep leaves everything as it was", async () => {
    const { calls } = mockBackend(() => undefined, [A]);
    renderApp("/chat");

    await userEvent.click(await screen.findByRole("button", { name: "Delete First chat" }));
    const group = screen.getByRole("group", { name: /Delete First chat/ });
    expect(group).toHaveTextContent("Delete this conversation?");
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);

    await userEvent.click(within(group).getByRole("button", { name: "Keep" }));
    expect(screen.getByRole("link", { name: /First chat/ })).toBeInTheDocument();
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
  });

  it("deletes a conversation after the confirmation", async () => {
    let gone = false;
    const { calls } = mockFetch((call) => {
      if (call.path in HEALTH_OK) return ok(HEALTH_OK[call.path]);
      if (call.path === "/auth/status") return ok({ auth_required: false, authenticated: true });
      if (call.path === "/chat/history") return ok(gone ? [B] : [A, B], { total: 2 });
      if (call.method === "DELETE") {
        gone = true;
        return ok({ deleted: true, id: A.id });
      }
    });
    renderApp("/chat");

    await userEvent.click(await screen.findByRole("button", { name: "Delete First chat" }));
    await userEvent.click(within(screen.getByRole("group", { name: /Delete First chat/ })).getByRole("button", { name: "Delete" }));

    await waitFor(() => expect(screen.queryByRole("link", { name: /First chat/ })).not.toBeInTheDocument());
    expect(screen.getByRole("link", { name: /Second chat/ })).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "DELETE").map((c) => c.path)).toEqual([`/chat/${A.id}`]);
  });

  it("leaves the conversation page when the open conversation is deleted", async () => {
    let gone = false;
    mockFetch((call) => {
      if (call.path in HEALTH_OK) return ok(HEALTH_OK[call.path]);
      if (call.path === "/auth/status") return ok({ auth_required: false, authenticated: true });
      if (call.path === "/chat/history") return ok(gone ? [] : [A], { total: 1 });
      if (call.method === "DELETE") {
        gone = true;
        return ok({ deleted: true, id: A.id });
      }
      if (call.path === `/chat/${A.id}`) return ok(DETAIL(A));
    });
    renderApp(`/chat/${A.id}`);

    await userEvent.click(await screen.findByRole("button", { name: "Delete First chat" }));
    await userEvent.click(within(screen.getByRole("group", { name: /Delete First chat/ })).getByRole("button", { name: "Delete" }));

    await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent(/^\/chat$/));
    expect(await screen.findByText("Ask about any GitHub repository")).toBeInTheDocument();
  });

  it("stays on the page when another conversation is deleted", async () => {
    mockFetch((call) => {
      if (call.path in HEALTH_OK) return ok(HEALTH_OK[call.path]);
      if (call.path === "/auth/status") return ok({ auth_required: false, authenticated: true });
      if (call.path === "/chat/history") return ok([A, B], { total: 2 });
      if (call.method === "DELETE") return ok({ deleted: true, id: B.id });
      if (call.path === `/chat/${A.id}`) return ok(DETAIL(A));
    });
    renderApp(`/chat/${A.id}`);

    await userEvent.click(await screen.findByRole("button", { name: "Delete Second chat" }));
    await userEvent.click(within(screen.getByRole("group", { name: /Delete Second chat/ })).getByRole("button", { name: "Delete" }));

    await waitFor(() => expect(screen.queryByRole("group")).not.toBeInTheDocument());
    expect(screen.getByTestId("location")).toHaveTextContent(`/chat/${A.id}`);
  });

  it("shows an error and keeps the conversation when the delete fails", async () => {
    mockBackend((call) => (call.method === "DELETE" ? fail(500, "internal_error", "Something went wrong on the server.") : undefined), [A]);
    renderApp("/chat");

    await userEvent.click(await screen.findByRole("button", { name: "Delete First chat" }));
    await userEvent.click(within(screen.getByRole("group", { name: /Delete First chat/ })).getByRole("button", { name: "Delete" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong on the server.");
    expect(screen.getByRole("group", { name: /Delete First chat/ })).toBeInTheDocument();
  });

  it("treats a conversation that is already gone as deleted", async () => {
    mockBackend((call) => (call.method === "DELETE" ? fail(404, "conversation_not_found", "That conversation does not exist.") : undefined), [A]);
    renderApp("/chat");

    await userEvent.click(await screen.findByRole("button", { name: "Delete First chat" }));
    await userEvent.click(within(screen.getByRole("group", { name: /Delete First chat/ })).getByRole("button", { name: "Delete" }));

    await waitFor(() => expect(screen.queryByRole("group")).not.toBeInTheDocument());
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("client methods", () => {
  it("uses PATCH and DELETE on the conversation address", async () => {
    const { calls } = mockFetch(() => ok({}));
    await api.renameConversation("abc", "New");
    await api.deleteConversation("abc");
    expect(calls.map((c) => `${c.method} ${c.path}`)).toEqual(["PATCH /chat/abc", "DELETE /chat/abc"]);
    expect(calls[0].body).toEqual({ title: "New" });
    expect(calls[1].body).toBeUndefined();
  });
});
