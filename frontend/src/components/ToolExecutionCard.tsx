import type { ToolExecution } from "../api/types";
import { formatDuration } from "../format";

const STATUS_TEXT: Record<string, string> = {
  ok: "ok",
  tool_error: "failed",
  invalid_arguments: "bad arguments",
  unknown_tool: "unknown tool",
  malformed: "malformed call",
  duplicate: "repeated",
  skipped: "skipped",
  timeout: "timed out",
};

export function ToolExecutionCard({ execution }: { execution: ToolExecution }) {
  const good = execution.status === "ok";
  return (
    <details className="tool-card">
      <summary>
        <span className="tool-name">{execution.tool}</span>
        <span className={`badge ${good ? "badge-ok" : "badge-bad"}`}>{STATUS_TEXT[execution.status] ?? execution.status}</span>
        <span className="muted small">{formatDuration(execution.duration_ms)}</span>
      </summary>
      <div className="tool-body">
        <div className="label">Arguments</div>
        <pre>{JSON.stringify(execution.arguments, null, 2)}</pre>
        <div className="label">Result</div>
        <pre>{execution.result_text || "(empty)"}</pre>
      </div>
    </details>
  );
}
