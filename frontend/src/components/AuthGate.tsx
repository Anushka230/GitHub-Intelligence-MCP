import { FormEvent, ReactNode, useCallback, useEffect, useState } from "react";
import { ApiError, api, getApiKey, onUnauthorized, setApiKey } from "../api/client";
import { ErrorBanner } from "./ErrorBanner";

type Phase = "checking" | "open" | "login";

function Login({ onDone, initialMessage }: { onDone: () => void; initialMessage?: string }) {
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [wrong, setWrong] = useState(Boolean(initialMessage));

  async function submit(event: FormEvent) {
    event.preventDefault();
    const candidate = key.trim();
    if (!candidate || busy) return;
    setBusy(true);
    setError(null);
    setWrong(false);
    try {
      const { data } = await api.authStatus(candidate);
      if (data.authenticated) {
        setApiKey(candidate);
        onDone();
      } else {
        setWrong(true);
      }
    } catch (problem) {
      setError(problem instanceof ApiError ? problem : new ApiError("unexpected_error", "Something unexpected went wrong.", 0));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page login">
      <h1>GitHub Intelligence</h1>
      <p className="muted">This backend needs an API key. It is the API_KEY value of the backend. It is kept in this tab only.</p>
      <form onSubmit={submit} className="login-form">
        <label htmlFor="api-key">API key</label>
        <input id="api-key" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} autoFocus />
        <button type="submit" className="primary" disabled={!key.trim() || busy}>
          {busy ? "Checking..." : "Sign in"}
        </button>
      </form>
      {wrong && (
        <div className="banner banner-error" role="alert">
          <strong>{initialMessage ?? "That key is not right."}</strong>
        </div>
      )}
      <ErrorBanner error={error} />
    </div>
  );
}

/** Shows the app, or asks for the API key when the backend wants one. Without API_KEY on the backend it is invisible. */
export function AuthGate({ children }: { children: (signOut: (() => void) | null) => ReactNode }) {
  const [phase, setPhase] = useState<Phase>("checking");
  const [required, setRequired] = useState(false);
  const [expired, setExpired] = useState(false);

  const check = useCallback(() => {
    const controller = new AbortController();
    api.authStatus(undefined, controller.signal).then(
      ({ data }) => {
        setRequired(data.auth_required);
        setPhase(data.auth_required && !data.authenticated ? "login" : "open");
      },
      // the backend can't be reached or has no such endpoint: show the app, its pages explain the problem
      () => setPhase("open"),
    );
    return () => controller.abort();
  }, []);

  useEffect(() => check(), [check]);
  useEffect(
    () =>
      onUnauthorized((hadKey) => {
        if (hadKey) setExpired(true);
        setPhase("login");
      }),
    [],
  );

  if (phase === "login") {
    return (
      <Login
        initialMessage={expired ? "The backend did not accept the saved key. Enter it again." : undefined}
        onDone={() => {
          setExpired(false);
          setPhase("open");
        }}
      />
    );
  }
  // while the first check runs the app is shown already: a backend without API_KEY (the usual case) should not wait for it,
  // and one that wants a key answers 401, which switches to the login just as well
  const signOut = required && getApiKey()
    ? () => {
        setApiKey(null);
        setExpired(false);
        setPhase("login");
      }
    : null;
  return <>{children(signOut)}</>;
}
