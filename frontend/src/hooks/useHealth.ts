import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Health } from "../api/types";

export type Dependency = "backend" | "ai" | "mcp";
export type HealthView = Record<Dependency, { status: "ok" | "down" | "unknown"; detail: string }>;

const UNKNOWN: HealthView = {
  backend: { status: "unknown", detail: "Checking..." },
  ai: { status: "unknown", detail: "Checking..." },
  mcp: { status: "unknown", detail: "Checking..." },
};

function view(result: PromiseSettledResult<{ data: Health }>, describe: (h: Health) => string): HealthView[Dependency] {
  if (result.status === "rejected") {
    const message = (result.reason as Error)?.message ?? "Not reachable";
    return { status: "down", detail: message };
  }
  const health = result.value.data;
  return health.status === "ok" ? { status: "ok", detail: describe(health) } : { status: "down", detail: health.detail ?? "Down" };
}

/** Checks the backend, the model and the MCP server now and then. */
export function useHealth(intervalMs = 30_000): HealthView {
  const [state, setState] = useState<HealthView>(UNKNOWN);

  useEffect(() => {
    let stopped = false;
    const controller = new AbortController();

    async function check() {
      const [backend, ai, mcp] = await Promise.allSettled([
        api.health(controller.signal),
        api.healthAi(controller.signal),
        api.healthMcp(controller.signal),
      ]);
      if (stopped) return;
      const backendView = view(backend, (h) => `Backend ${h.version ?? ""} is running`.replace("  ", " "));
      // when the backend itself is unreachable, the other two cannot be known
      const unreachable = backendView.status === "down" && backend.status === "rejected";
      setState({
        backend: backendView,
        ai: unreachable ? { status: "unknown", detail: "Backend not reachable" } : view(ai, (h) => `Model ${h.model} is ready`),
        mcp: unreachable ? { status: "unknown", detail: "Backend not reachable" } : view(mcp, (h) => `${h.tool_count ?? 0} tools available`),
      });
    }

    void check();
    const timer = setInterval(check, intervalMs);
    return () => {
      stopped = true;
      controller.abort();
      clearInterval(timer);
    };
  }, [intervalMs]);

  return state;
}
