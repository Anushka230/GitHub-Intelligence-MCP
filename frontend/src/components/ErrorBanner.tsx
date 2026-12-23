import { ApiError } from "../api/client";

interface Props {
  error: ApiError | null;
  onRetry?: () => void;
  onDismiss?: () => void;
}

const HINTS: Record<string, string> = {
  network_error: "Start the backend with: uvicorn backend.main:app --port 8000",
  ai_unavailable: "Start Ollama and try again.",
  ai_model_missing: "Install the model with: ollama pull llama3.2:3b",
  mcp_unavailable: "The GitHub tool server is not available. It is started again on the next request.",
  rate_limited: "You are sending requests too fast. Wait a moment.",
  too_many_failed_attempts: "Too many wrong keys. Wait a moment before trying again.",
  request_timeout: "The backend stopped a request that took too long. Try again.",
  github_token_missing: "Add GITHUB_TOKEN to the .env file of the backend.",
};

export function ErrorBanner({ error, onRetry, onDismiss }: Props) {
  if (!error) return null;
  return (
    <div className="banner banner-error" role="alert">
      <div>
        <strong>{error.message}</strong>
        {error.retryAfter !== undefined && <div className="muted">Try again in {error.retryAfter} seconds.</div>}
        {HINTS[error.code] && <div className="muted">{HINTS[error.code]}</div>}
        <div className="muted small">
          {error.code}
          {error.requestId ? ` · request ${error.requestId}` : ""}
        </div>
      </div>
      <div className="banner-actions">
        {onRetry && <button onClick={onRetry}>Try again</button>}
        {onDismiss && (
          <button className="ghost" onClick={onDismiss} aria-label="Dismiss">
            ×
          </button>
        )}
      </div>
    </div>
  );
}
