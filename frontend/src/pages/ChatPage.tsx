import { KeyboardEvent, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ApiError, api, isAbort } from "../api/client";
import type { AnswerMetadata, ChatData, Message, ToolExecution } from "../api/types";
import { ErrorBanner } from "../components/ErrorBanner";
import { Markdown } from "../components/Markdown";
import { Spinner } from "../components/Spinner";
import { ToolExecutionCard } from "../components/ToolExecutionCard";
import { formatDuration, timeAgo } from "../format";
import { useAsync } from "../hooks/useAsync";

const MAX_MESSAGE_CHARS = 4000;
const EXAMPLES = [
  "How many open and closed issues does modelcontextprotocol/python-sdk have?",
  "Show me the 3 oldest open issues of modelcontextprotocol/python-sdk",
  "What were the last 5 commits in modelcontextprotocol/python-sdk?",
  "What programming languages does modelcontextprotocol/python-sdk use?",
];

interface UiMessage {
  key: string;
  role: "user" | "assistant";
  content: string;
  tool_executions: ToolExecution[];
  metadata: AnswerMetadata | null;
}

const fromStored = (m: Message): UiMessage => ({
  key: `m${m.id}`,
  role: m.role,
  content: m.content,
  tool_executions: m.tool_executions,
  metadata: m.metadata,
});

const fromAnswer = (d: ChatData): UiMessage => ({
  key: `m${d.message_id}`,
  role: "assistant",
  content: d.answer,
  tool_executions: d.tool_executions,
  metadata: d.metadata,
});

function toApiError(error: unknown): ApiError {
  return error instanceof ApiError ? error : new ApiError("unexpected_error", "Something unexpected went wrong.", 0);
}

export function ChatPage() {
  const { conversationId } = useParams();
  const navigate = useNavigate();
  const history = useAsync((signal) => api.history(50, 0, signal), []);

  const [messages, setMessages] = useState<UiMessage[]>([]);
  const [loadingConversation, setLoadingConversation] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState("");
  const [input, setInput] = useState("");
  const [pendingIn, setPendingIn] = useState<{ id: string | undefined } | null>(null);
  // a question is only shown as pending in the conversation it was asked in
  const sending = pendingIn !== null && pendingIn.id === conversationId;
  const [elapsed, setElapsed] = useState(0);

  const abortRef = useRef<AbortController | null>(null);
  const shownId = useRef<string | undefined>(undefined); // the conversation the messages on screen belong to
  const activeId = useRef<string | undefined>(conversationId);
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  activeId.current = conversationId;

  // show the conversation of the address, unless it is the one on screen already
  useEffect(() => {
    if (conversationId === shownId.current) return;
    setError(null);
    setNotice("");
    if (!conversationId) {
      shownId.current = undefined;
      setMessages([]);
      return;
    }
    const controller = new AbortController();
    setLoadingConversation(true);
    api.conversation(conversationId, controller.signal).then(
      ({ data }) => {
        shownId.current = conversationId;
        setMessages(data.messages.map(fromStored));
        setLoadingConversation(false);
      },
      (problem) => {
        if (isAbort(problem)) return;
        setMessages([]);
        setError(toApiError(problem));
        setLoadingConversation(false);
      },
    );
    return () => controller.abort();
  }, [conversationId]);

  useEffect(() => {
    if (!sending) return;
    setElapsed(0);
    const timer = setInterval(() => setElapsed((s) => s + 1), 1000);
    return () => clearInterval(timer);
  }, [sending]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, sending]);

  useEffect(() => () => abortRef.current?.abort(), []);

  async function send(text: string) {
    const question = text.trim();
    if (!question || sending) return;
    const startedIn = conversationId;
    const optimistic: UiMessage = { key: `u${Date.now()}`, role: "user", content: question, tool_executions: [], metadata: null };
    setError(null);
    setNotice("");
    setInput("");
    const pending = { id: startedIn };
    setPendingIn(pending);
    setMessages((current) => [...current, optimistic]);
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const { data } = await api.chat(question, startedIn, controller.signal);
      history.reload();
      if (activeId.current !== startedIn) return; // the user moved to another conversation meanwhile
      shownId.current = data.conversation_id;
      setMessages((current) => [...current, fromAnswer(data)]);
      if (!startedIn) navigate(`/chat/${data.conversation_id}`);
    } catch (problem) {
      if (activeId.current !== startedIn) return;
      setMessages((current) => current.filter((m) => m.key !== optimistic.key));
      setInput(question);
      if (isAbort(problem)) setNotice("Stopped waiting. If the model had already started, the answer may still appear in your history.");
      else setError(toApiError(problem));
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
      setPendingIn((current) => (current === pending ? null : current));
    }
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void send(input);
    }
  }

  const conversations = history.data?.data ?? [];
  const [renaming, setRenaming] = useState<{ id: string; title: string } | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [sidebarError, setSidebarError] = useState<ApiError | null>(null);

  async function saveRename() {
    if (!renaming) return;
    const title = renaming.title.trim();
    const current = conversations.find((c) => c.id === renaming.id);
    if (!title || title === current?.title) {
      setRenaming(null);
      return;
    }
    setBusyId(renaming.id);
    setSidebarError(null);
    try {
      await api.renameConversation(renaming.id, title);
      setRenaming(null);
      history.reload();
    } catch (problem) {
      setSidebarError(toApiError(problem));
    } finally {
      setBusyId(null);
    }
  }

  async function remove(id: string) {
    setBusyId(id);
    setSidebarError(null);
    try {
      await api.deleteConversation(id);
      setConfirmDelete(null);
      history.reload();
      if (id === conversationId) {
        shownId.current = undefined;
        setMessages([]);
        navigate("/chat");
      }
    } catch (problem) {
      const failure = toApiError(problem);
      if (failure.code === "conversation_not_found") {
        setConfirmDelete(null); // it is gone already, the list is just out of date
        history.reload();
      } else {
        setSidebarError(failure);
      }
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="chat-layout">
      <aside className="sidebar" aria-label="Conversations">
        <button className="primary new-chat" onClick={() => navigate("/chat")}>
          + New chat
        </button>
        {history.loading && !history.data && <Spinner label="Loading conversations..." />}
        {history.error && <ErrorBanner error={history.error} onRetry={history.reload} />}
        {history.data && conversations.length === 0 && <p className="muted small">No conversations yet.</p>}
        <ErrorBanner error={sidebarError} onDismiss={() => setSidebarError(null)} />
        <ul className="conversation-list">
          {conversations.map((c) => (
            <li key={c.id}>
              {renaming?.id === c.id ? (
                <form
                  className="rename-form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void saveRename();
                  }}
                >
                  <input
                    aria-label="New title"
                    value={renaming.title}
                    maxLength={120}
                    autoFocus
                    onChange={(event) => setRenaming({ id: c.id, title: event.target.value })}
                    onKeyDown={(event) => event.key === "Escape" && setRenaming(null)}
                  />
                  <button type="submit" className="primary" disabled={busyId === c.id || !renaming.title.trim()}>
                    Save
                  </button>
                  <button type="button" onClick={() => setRenaming(null)}>
                    Cancel
                  </button>
                </form>
              ) : confirmDelete === c.id ? (
                <div className="confirm-delete" role="group" aria-label={`Delete ${c.title}?`}>
                  <span>Delete this conversation?</span>
                  <button className="danger" onClick={() => void remove(c.id)} disabled={busyId === c.id}>
                    Delete
                  </button>
                  <button onClick={() => setConfirmDelete(null)}>Keep</button>
                </div>
              ) : (
                <div className="conversation-item">
                  <Link to={`/chat/${c.id}`} className={c.id === conversationId ? "active" : undefined} aria-current={c.id === conversationId ? "page" : undefined}>
                    <span className="conversation-title">{c.title}</span>
                    <span className="muted small">
                      {timeAgo(c.updated_at)} · {c.message_count} messages
                    </span>
                  </Link>
                  <div className="conversation-actions">
                    <button className="ghost" aria-label={`Rename ${c.title}`} title="Rename" onClick={() => { setConfirmDelete(null); setRenaming({ id: c.id, title: c.title }); }}>
                      ✎
                    </button>
                    <button className="ghost" aria-label={`Delete ${c.title}`} title="Delete" onClick={() => { setRenaming(null); setConfirmDelete(c.id); }}>
                      🗑
                    </button>
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>
      </aside>

      <section className="chat-main">
        <div className="thread" aria-live="polite">
          {loadingConversation && <Spinner label="Loading conversation..." />}
          {!loadingConversation && messages.length === 0 && !sending && (
            <div className="empty">
              <h1>Ask about any GitHub repository</h1>
              <p className="muted">A local AI model picks read-only GitHub tools and answers from real data. Try one of these:</p>
              <div className="examples">
                {EXAMPLES.map((example) => (
                  <button
                    key={example}
                    className="example"
                    onClick={() => {
                      setInput(example);
                      inputRef.current?.focus();
                    }}
                  >
                    {example}
                  </button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m) => (
            <article key={m.key} className={`message message-${m.role}`} aria-label={m.role === "user" ? "You" : "Assistant"}>
              <div className="who">{m.role === "user" ? "You" : "Assistant"}</div>
              {m.role === "user" ? <p className="user-text">{m.content}</p> : <Markdown text={m.content} />}
              {m.tool_executions.length > 0 && (
                <div className="tools-used">
                  <div className="label">Tools used</div>
                  {m.tool_executions.map((execution, index) => (
                    <ToolExecutionCard key={index} execution={execution} />
                  ))}
                </div>
              )}
              {m.metadata && (
                <div className="meta muted small">
                  {m.metadata.model} · {formatDuration(m.metadata.duration_ms)} · {m.metadata.prompt_tokens + m.metadata.completion_tokens} tokens
                  {m.metadata.stopped_reason !== "answered" && ` · stopped: ${m.metadata.stopped_reason}`}
                </div>
              )}
            </article>
          ))}
          {sending && (
            <div className="message message-assistant pending" role="status">
              <div className="who">Assistant</div>
              <Spinner label={`Thinking... ${elapsed} s`} />
              <div className="muted small">A local model on a CPU can need a few minutes, the first answer also loads the model.</div>
            </div>
          )}
          <div ref={bottomRef} />
        </div>

        <ErrorBanner error={error} onDismiss={() => setError(null)} onRetry={input ? () => void send(input) : undefined} />
        {notice && (
          <div className="banner" role="status">
            {notice}
          </div>
        )}

        <form
          className="composer"
          onSubmit={(event) => {
            event.preventDefault();
            void send(input);
          }}
        >
          <textarea
            ref={inputRef}
            value={input}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={onKeyDown}
            placeholder="Ask about a repository, for example: open issues in owner/repo"
            aria-label="Your question"
            rows={2}
            maxLength={MAX_MESSAGE_CHARS}
            disabled={sending}
          />
          {sending ? (
            <button type="button" onClick={() => abortRef.current?.abort()}>
              Stop
            </button>
          ) : (
            <button type="submit" className="primary" disabled={!input.trim()}>
              Send
            </button>
          )}
        </form>
      </section>
    </div>
  );
}
