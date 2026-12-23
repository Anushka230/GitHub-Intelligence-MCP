import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { ANSWER, fail, mockBackend, mockFetch, ok, renderApp } from "./helpers";

const CONVERSATION = {
  id: "22222222-2222-2222-2222-222222222222",
  title: "Open issues of octo/demo",
  created_at: "2026-12-23T10:00:00Z",
  updated_at: "2026-12-23T10:05:00Z",
  message_count: 2,
};
const STORED = {
  ...CONVERSATION,
  messages: [
    { id: 1, role: "user", content: "Open issues of octo/demo?", created_at: "2026-12-23T10:00:00Z", tool_executions: [], metadata: null },
    { id: 2, role: "assistant", content: "There are **3** open issues.", created_at: "2026-12-23T10:00:09Z", metadata: ANSWER.metadata,
      tool_executions: [{ tool: "list_issues", arguments: { owner: "octo", repo: "demo" }, status: "ok", result_text: "Bug 1", duration_ms: 120 }] },
  ],
};

const box = () => screen.getByRole("textbox", { name: "Your question" });

describe("chat page", () => {
  it("shows examples on an empty chat and puts a clicked example into the box", async () => {
    mockBackend();
    renderApp("/chat");

    const example = await screen.findByRole("button", { name: /How many open and closed issues/ });
    await userEvent.click(example);

    expect(box()).toHaveValue(example.textContent);
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  });

  it("keeps Send disabled for a blank question", async () => {
    mockBackend();
    renderApp("/chat");

    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    await userEvent.type(box(), "   ");
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  });

  it("sends a question, shows the answer with its tools and moves to the conversation address", async () => {
    const { calls } = mockBackend((call) => (call.path === "/chat" && call.method === "POST" ? ok(ANSWER) : undefined));
    renderApp("/chat");

    await userEvent.type(box(), "How many issues?");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));

    const reply = await screen.findByRole("article", { name: "Assistant" });
    expect(within(reply).getByText("147").tagName).toBe("STRONG");
    expect(within(reply).getByText("get_issue_counts")).toBeInTheDocument();
    expect(within(reply).getByText(/llama3.2:3b · 4.2 s · 120 tokens/)).toBeInTheDocument();
    expect(screen.getByRole("article", { name: "You" })).toHaveTextContent("How many issues?");
    expect(calls.find((c) => c.path === "/chat")?.body).toEqual({ message: "How many issues?" });
    expect(box()).toHaveValue("");
    // the history is loaded again so the new conversation shows up
    await waitFor(() => expect(calls.filter((c) => c.path === "/chat/history").length).toBeGreaterThanOrEqual(2));
  });

  it("moves to the address of a new conversation without loading it again", async () => {
    const { calls } = mockBackend((call) => (call.path === "/chat" ? ok(ANSWER) : undefined));
    renderApp("/chat");

    expect(screen.getByTestId("location")).toHaveTextContent(/^\/chat$/);
    await userEvent.type(box(), "hello{Enter}");

    await screen.findByRole("article", { name: "Assistant" });
    await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent(`/chat/${ANSWER.conversation_id}`));
    expect(screen.getAllByRole("article")).toHaveLength(2);
    expect(calls.some((c) => c.path === `/chat/${ANSWER.conversation_id}`)).toBe(false);
  });

  it("sends with Enter and adds a new line with Shift+Enter", async () => {
    const { calls } = mockBackend((call) => (call.path === "/chat" ? ok(ANSWER) : undefined));
    renderApp("/chat");

    await userEvent.type(box(), "line one{Shift>}{Enter}{/Shift}line two");
    expect(box()).toHaveValue("line one\nline two");
    expect(calls.some((c) => c.path === "/chat")).toBe(false);

    await userEvent.type(box(), "{Enter}");
    await screen.findByRole("article", { name: "Assistant" });
    expect(calls.find((c) => c.path === "/chat")?.body.message).toBe("line one\nline two");
  });

  it("shows that the model is working and lets the user stop waiting", async () => {
    mockBackend((call) => (call.path === "/chat" ? "never" : undefined));
    renderApp("/chat");

    await userEvent.type(box(), "slow question{Enter}");

    expect(await screen.findByText(/Thinking\.\.\./)).toBeInTheDocument();
    expect(box()).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Stop" }));

    expect(await screen.findByText(/Stopped waiting/)).toBeInTheDocument();
    expect(screen.queryByText(/Thinking/)).not.toBeInTheDocument();
    expect(box()).toHaveValue("slow question");
    expect(screen.queryByRole("article", { name: "You" })).not.toBeInTheDocument();
  });

  it("shows an error with a hint and the request id, and gives the question back", async () => {
    mockBackend((call) => (call.path === "/chat" ? fail(503, "ai_unavailable", "The local AI model (Ollama) is not reachable.") : undefined));
    renderApp("/chat");

    await userEvent.type(box(), "hello{Enter}");

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The local AI model (Ollama) is not reachable.");
    expect(alert).toHaveTextContent("Start Ollama and try again.");
    expect(alert).toHaveTextContent("ai_unavailable · request req-123");
    expect(box()).toHaveValue("hello");
    expect(screen.queryByRole("article", { name: "You" })).not.toBeInTheDocument();
  });

  it("can try the same question again after an error", async () => {
    let attempts = 0;
    const { calls } = mockBackend((call) => {
      if (call.path !== "/chat") return undefined;
      attempts += 1;
      return attempts === 1 ? fail(504, "ai_timeout", "The AI model took too long to answer.") : ok(ANSWER);
    });
    renderApp("/chat");

    await userEvent.type(box(), "again please{Enter}");
    await userEvent.click(await screen.findByRole("button", { name: "Try again" }));

    await screen.findByRole("article", { name: "Assistant" });
    expect(calls.filter((c) => c.path === "/chat").map((c) => c.body.message)).toEqual(["again please", "again please"]);
  });

  it("lists the conversations and opens one with its tools", async () => {
    mockBackend((call) => (call.path === `/chat/${CONVERSATION.id}` ? ok(STORED) : undefined), [CONVERSATION]);
    renderApp("/chat");

    const link = await screen.findByRole("link", { name: /Open issues of octo\/demo/ });
    expect(link).toHaveTextContent("2 messages");
    await userEvent.click(link);

    const reply = await screen.findByRole("article", { name: "Assistant" });
    expect(within(reply).getByText("3").tagName).toBe("STRONG");
    expect(within(reply).getByText("list_issues")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Open issues of octo\/demo/ })).toHaveAttribute("aria-current", "page");
  });

  it("continues the open conversation with its id", async () => {
    const { calls } = mockBackend((call) => {
      if (call.path === `/chat/${CONVERSATION.id}`) return ok(STORED);
      if (call.path === "/chat") return ok({ ...ANSWER, message_id: 4, conversation_id: CONVERSATION.id });
      return undefined;
    }, [CONVERSATION]);
    renderApp(`/chat/${CONVERSATION.id}`);

    await screen.findByText("Open issues of octo/demo?");
    await userEvent.type(box(), "and the closed ones?{Enter}");

    await waitFor(() => expect(screen.getAllByRole("article", { name: "Assistant" })).toHaveLength(2));
    expect(calls.find((c) => c.path === "/chat")?.body).toEqual({ message: "and the closed ones?", conversation_id: CONVERSATION.id });
    // it stays in the same conversation and does not reload it
    expect(calls.filter((c) => c.path === `/chat/${CONVERSATION.id}`)).toHaveLength(1);
  });

  it("shows an unknown conversation as an error", async () => {
    mockBackend((call) => (call.path.startsWith("/chat/3333") ? fail(404, "conversation_not_found", "That conversation does not exist.") : undefined));
    renderApp("/chat/33333333-3333-3333-3333-333333333333");

    expect(await screen.findByRole("alert")).toHaveTextContent("That conversation does not exist.");
  });

  it("starts a fresh chat with the New chat button", async () => {
    mockBackend((call) => (call.path === `/chat/${CONVERSATION.id}` ? ok(STORED) : undefined), [CONVERSATION]);
    renderApp(`/chat/${CONVERSATION.id}`);
    await screen.findByText("Open issues of octo/demo?");

    await userEvent.click(screen.getByRole("button", { name: "+ New chat" }));

    expect(await screen.findByRole("heading", { name: /Ask about any GitHub repository/ })).toBeInTheDocument();
    expect(screen.queryByRole("article")).not.toBeInTheDocument();
  });

  it("shows the answer of the model as text, markup in it does not run", async () => {
    const evil = 'Look: <img src=x onerror="window.hacked=1"> <script>window.hacked=2</script> [click](javascript:alert(1)) [ok](https://example.com)';
    mockBackend((call) => (call.path === "/chat" ? ok({ ...ANSWER, answer: evil, tool_executions: [] }) : undefined));
    renderApp("/chat");

    await userEvent.type(box(), "x{Enter}");

    const reply = await screen.findByRole("article", { name: "Assistant" });
    expect(reply.querySelector("img")).toBeNull();
    expect(reply.querySelector("script")).toBeNull();
    expect((window as any).hacked).toBeUndefined();
    const ok_link = within(reply).getByRole("link", { name: "ok" });
    expect(ok_link).toHaveAttribute("href", "https://example.com");
    expect(ok_link).toHaveAttribute("rel", "noopener noreferrer");
    expect(reply.querySelector('a[href^="javascript"]')).toBeNull();
  });

  it("marks failed tools in the cards and shows when the model stopped early", async () => {
    const answer = {
      ...ANSWER,
      tool_executions: [{ tool: "list_issues", arguments: {}, status: "tool_error", result_text: "Repository 'a/b' was not found.", duration_ms: 90 }],
      metadata: { ...ANSWER.metadata, stopped_reason: "max_rounds" },
    };
    mockBackend((call) => (call.path === "/chat" ? ok(answer) : undefined));
    renderApp("/chat");

    await userEvent.type(box(), "x{Enter}");

    const reply = await screen.findByRole("article", { name: "Assistant" });
    expect(within(reply).getByText("failed")).toHaveClass("badge-bad");
    expect(within(reply).getByText(/Repository 'a\/b' was not found\./)).toBeInTheDocument();
    expect(reply).toHaveTextContent("stopped: max_rounds");
  });

  it("limits the question to the length the backend accepts", async () => {
    mockBackend();
    renderApp("/chat");

    expect(box()).toHaveAttribute("maxlength", "4000");
  });

  it("shows an error when the conversation list cannot be loaded", async () => {
    mockFetch((call) => (call.path === "/chat/history" ? fail(500, "internal_error", "Something went wrong on the server.") : ok({ status: "ok" })));
    renderApp("/chat");

    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong on the server.");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});
