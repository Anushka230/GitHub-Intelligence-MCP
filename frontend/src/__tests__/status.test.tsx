import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fail, mockFetch, ok, renderApp } from "./helpers";

describe("status bar", () => {
  it("shows backend, model and tools as ready", async () => {
    mockFetch((call) => {
      if (call.path === "/health") return ok({ status: "ok", version: "0.1.0" });
      if (call.path === "/health/ai") return ok({ status: "ok", model: "llama3.2:3b" });
      if (call.path === "/health/mcp") return ok({ status: "ok", tool_count: 21 });
      return ok([]);
    });
    renderApp("/repositories");

    expect(await screen.findByTitle("Model llama3.2:3b is ready")).toHaveClass("pill-ok");
    expect(screen.getByTitle("21 tools available")).toHaveClass("pill-ok");
    expect(screen.getByTitle("Backend 0.1.0 is running")).toHaveClass("pill-ok");
  });

  it("shows a down dependency with the reason from the backend", async () => {
    mockFetch((call) => {
      if (call.path === "/health") return ok({ status: "ok", version: "0.1.0" });
      const down = { success: false, data: { status: "down", detail: call.path.endsWith("ai") ? "Ollama did not answer in time." : "The MCP server is not available." }, meta: {} };
      return new Response(JSON.stringify(down), { status: 503 });
    });
    renderApp("/repositories");

    expect(await screen.findByTitle("Ollama did not answer in time.")).toHaveClass("pill-down");
    expect(screen.getByTitle("The MCP server is not available.")).toHaveClass("pill-down");
    expect(screen.getByTitle("Backend 0.1.0 is running")).toHaveClass("pill-ok");
  });

  it("says the backend is down and the rest unknown when nothing answers", async () => {
    mockFetch(() => {
      throw new TypeError("Failed to fetch");
    });
    renderApp("/repositories");

    expect(await screen.findByTitle(/Can't reach the backend/)).toHaveClass("pill-down");
    expect(screen.getAllByTitle("Backend not reachable")).toHaveLength(2);
    expect(screen.getAllByTitle("Backend not reachable")[0]).toHaveClass("pill-unknown");
  });

  it("is readable for screen readers", async () => {
    mockFetch((call) => (call.path.startsWith("/health") ? fail(500, "internal_error", "Something went wrong on the server.") : ok([])));
    renderApp("/repositories");

    expect(await screen.findByText(/: down\. Something went wrong/)).toBeInTheDocument();
    expect(screen.getAllByText(/: unknown\. Backend not reachable/)).toHaveLength(2);
  });
});

describe("navigation", () => {
  it("opens the chat from the start address and has links to every page", async () => {
    mockFetch(() => ok([]));
    renderApp("/");

    expect(await screen.findByRole("heading", { name: /Ask about any GitHub repository/ })).toBeInTheDocument();
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(nav).toHaveTextContent("ChatRepositoriesTools");
  });

  it("shows a message for an address that does not exist", async () => {
    mockFetch(() => ok([]));
    renderApp("/nowhere");

    expect(await screen.findByRole("heading", { name: "Page not found" })).toBeInTheDocument();
  });
});
