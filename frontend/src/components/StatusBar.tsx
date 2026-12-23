import { HealthView, useHealth } from "../hooks/useHealth";

const LABELS: Record<keyof HealthView, string> = { backend: "Backend", ai: "AI model", mcp: "GitHub tools" };

export function StatusBar() {
  const health = useHealth();
  return (
    <ul className="status-bar" aria-label="System status">
      {(Object.keys(LABELS) as (keyof HealthView)[]).map((key) => (
        <li key={key} className={`pill pill-${health[key].status}`} title={health[key].detail}>
          <span className="dot" aria-hidden="true" />
          <span>{LABELS[key]}</span>
          <span className="sr-only">: {health[key].status === "ok" ? "ok" : health[key].status === "down" ? "down" : "unknown"}. {health[key].detail}</span>
        </li>
      ))}
    </ul>
  );
}
