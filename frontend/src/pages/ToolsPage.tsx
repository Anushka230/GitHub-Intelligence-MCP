import { useEffect, useState } from "react";
import { ApiError, api, isAbort } from "../api/client";
import type { ExecuteResult, ToolInfo } from "../api/types";
import { ErrorBanner } from "../components/ErrorBanner";
import { Spinner } from "../components/Spinner";
import { formatDuration } from "../format";
import { useAsync } from "../hooks/useAsync";

/** `{"owner": "", "repo": ""}` for the required arguments, so the form starts with the right keys. */
export function argumentTemplate(tool: ToolInfo): string {
  const properties = tool.input_schema.properties ?? {};
  const template: Record<string, unknown> = {};
  for (const name of tool.input_schema.required ?? []) {
    const type = properties[name]?.type;
    template[name] = type === "integer" || type === "number" ? 0 : type === "boolean" ? false : "";
  }
  return JSON.stringify(template, null, 2);
}

export function ToolsPage() {
  const tools = useAsync((signal) => api.tools(signal), []);
  const [selected, setSelected] = useState<string | null>(null);
  const list = tools.data?.data ?? [];
  const tool = list.find((t) => t.name === selected) ?? null;

  return (
    <div className="page">
      <h1>MCP tools</h1>
      <p className="muted">The read-only tools the AI assistant can use. You can also run one directly.</p>
      {tools.loading && <Spinner />}
      <ErrorBanner error={tools.error} onRetry={tools.reload} />
      {tools.data && (
        <div className="tools-layout">
          <ul className="tool-list" aria-label="Tools">
            {list.map((t) => (
              <li key={t.name}>
                <button className={t.name === selected ? "tool-item active" : "tool-item"} onClick={() => setSelected(t.name)}>
                  {t.name}
                </button>
              </li>
            ))}
          </ul>
          <section className="tool-detail">{tool ? <ToolRunner key={tool.name} tool={tool} /> : <p className="muted">Pick a tool.</p>}</section>
        </div>
      )}
    </div>
  );
}

function ToolRunner({ tool }: { tool: ToolInfo }) {
  const [text, setText] = useState(() => argumentTemplate(tool));
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<ExecuteResult | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [parseError, setParseError] = useState("");
  const properties = Object.entries(tool.input_schema.properties ?? {});
  const required = new Set(tool.input_schema.required ?? []);

  useEffect(() => {
    setResult(null);
    setError(null);
  }, [tool.name]);

  async function run() {
    setParseError("");
    let args: unknown;
    try {
      args = text.trim() ? JSON.parse(text) : {};
    } catch {
      setParseError("The arguments are not valid JSON.");
      return;
    }
    if (typeof args !== "object" || args === null || Array.isArray(args)) {
      setParseError("The arguments must be a JSON object, for example {\"owner\": \"python\"}.");
      return;
    }
    setRunning(true);
    setError(null);
    setResult(null);
    try {
      setResult((await api.executeTool(tool.name, args as Record<string, unknown>)).data);
    } catch (problem) {
      if (!isAbort(problem)) setError(problem instanceof ApiError ? problem : new ApiError("unexpected_error", "Something unexpected went wrong.", 0));
    } finally {
      setRunning(false);
    }
  }

  return (
    <div>
      <h2>{tool.name}</h2>
      <p>{tool.description}</p>
      {properties.length > 0 && (
        <table className="table small-table">
          <thead>
            <tr><th>Argument</th><th>Type</th><th>Required</th></tr>
          </thead>
          <tbody>
            {properties.map(([name, spec]) => (
              <tr key={name}>
                <td><code>{name}</code></td>
                <td>{spec.type ?? "any"}</td>
                <td>{required.has(name) ? "yes" : `no${spec.default !== undefined ? ` (default ${JSON.stringify(spec.default)})` : ""}`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <label htmlFor="tool-args" className="label">Arguments (JSON)</label>
      <textarea id="tool-args" className="code-input" rows={6} value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} />
      {parseError && <p className="form-error" role="alert">{parseError}</p>}
      <button className="primary" onClick={() => void run()} disabled={running}>
        {running ? "Running..." : "Run tool"}
      </button>
      <ErrorBanner error={error} />
      {result && (
        <div className="result" aria-label="Result">
          <div>
            <span className={`badge ${result.is_error ? "badge-bad" : "badge-ok"}`}>{result.is_error ? "tool reported an error" : "ok"}</span>{" "}
            <span className="muted small">{formatDuration(result.duration_ms)}</span>
          </div>
          <pre>{result.is_error || result.data == null ? result.text : JSON.stringify(result.data, null, 2)}</pre>
        </div>
      )}
    </div>
  );
}
