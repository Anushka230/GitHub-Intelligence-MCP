import { fireEvent, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { ToolInfo } from "../api/types";
import { argumentTemplate } from "../pages/ToolsPage";
import { fail, mockBackend, ok, renderApp } from "./helpers";

const TOOLS: ToolInfo[] = [
  {
    name: "list_issues", description: "List the issues of a repository.", output_schema: null,
    input_schema: { type: "object", properties: { owner: { type: "string" }, repo: { type: "string" }, limit: { type: "integer", default: 10 } }, required: ["owner", "repo"] },
  },
  { name: "hello", description: "Checks that the server runs.", output_schema: null, input_schema: { type: "object", properties: { name: { type: "string" } }, required: ["name"] } },
];

function toolBackend(execute: (body: any) => Response = () => ok({ tool: "list_issues", is_error: false, text: "[]", data: [{ number: 1 }], duration_ms: 12 })) {
  return mockBackend((call) => {
    if (call.path === "/mcp/tools") return ok(TOOLS);
    if (call.path.endsWith("/execute")) return execute(call.body);
    return undefined;
  });
}

describe("tools page", () => {
  it("lists the tools and shows the arguments of the selected one", async () => {
    toolBackend();
    renderApp("/tools");

    await userEvent.click(await screen.findByRole("button", { name: "list_issues" }));

    expect(screen.getByText("List the issues of a repository.")).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "limit" })).toBeInTheDocument();
    expect(screen.getByText("no (default 10)")).toBeInTheDocument();
    expect(screen.getByLabelText("Arguments (JSON)")).toHaveValue('{\n  "owner": "",\n  "repo": ""\n}');
  });

  it("runs a tool with the typed arguments and shows the structured result", async () => {
    const { calls } = toolBackend();
    renderApp("/tools");
    await userEvent.click(await screen.findByRole("button", { name: "list_issues" }));

    fireEvent.change(screen.getByLabelText("Arguments (JSON)"), { target: { value: '{"owner": "octo", "repo": "demo", "limit": 3}' } });
    await userEvent.click(screen.getByRole("button", { name: "Run tool" }));

    const result = await screen.findByLabelText("Result");
    expect(result).toHaveTextContent("ok");
    expect(result).toHaveTextContent('"number": 1');
    expect(calls.find((c) => c.path.endsWith("/execute"))).toMatchObject({
      method: "POST", path: "/mcp/tools/list_issues/execute", body: { arguments: { owner: "octo", repo: "demo", limit: 3 } },
    });
  });

  it("refuses arguments that are not a JSON object without calling the backend", async () => {
    const { calls } = toolBackend();
    renderApp("/tools");
    await userEvent.click(await screen.findByRole("button", { name: "hello" }));

    for (const [text, message] of [["{oops", /not valid JSON/], ["[1, 2]", /must be a JSON object/], ["5", /must be a JSON object/]] as const) {
      fireEvent.change(screen.getByLabelText("Arguments (JSON)"), { target: { value: text } });
      await userEvent.click(screen.getByRole("button", { name: "Run tool" }));
      expect(await screen.findByRole("alert")).toHaveTextContent(message);
    }
    expect(calls.some((c) => c.path.endsWith("/execute"))).toBe(false);
  });

  it("shows a failure the tool reported as text", async () => {
    toolBackend(() => ok({ tool: "list_issues", is_error: true, text: "Repository 'octo/nope' was not found.", data: null, duration_ms: 90 }));
    renderApp("/tools");
    await userEvent.click(await screen.findByRole("button", { name: "list_issues" }));

    await userEvent.click(screen.getByRole("button", { name: "Run tool" }));

    const result = await screen.findByLabelText("Result");
    expect(result).toHaveTextContent("tool reported an error");
    expect(result).toHaveTextContent("Repository 'octo/nope' was not found.");
  });

  it("shows the reason when the backend refuses the arguments", async () => {
    toolBackend(() => fail(422, "invalid_tool_arguments", "Invalid arguments for list_issues: repo is required."));
    renderApp("/tools");
    await userEvent.click(await screen.findByRole("button", { name: "list_issues" }));

    await userEvent.click(screen.getByRole("button", { name: "Run tool" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid arguments for list_issues: repo is required.");
    expect(screen.queryByLabelText("Result")).not.toBeInTheDocument();
  });

  it("forgets the old result when another tool is picked", async () => {
    toolBackend();
    renderApp("/tools");
    await userEvent.click(await screen.findByRole("button", { name: "list_issues" }));
    await userEvent.click(screen.getByRole("button", { name: "Run tool" }));
    await screen.findByLabelText("Result");

    await userEvent.click(screen.getByRole("button", { name: "hello" }));

    expect(screen.queryByLabelText("Result")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Arguments (JSON)")).toHaveValue('{\n  "name": ""\n}');
  });

  it("explains when the tool server is not available", async () => {
    mockBackend((call) => (call.path === "/mcp/tools" ? fail(503, "mcp_unavailable", "The MCP server is not available.") : undefined));
    renderApp("/tools");

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The MCP server is not available.");
    expect(alert).toHaveTextContent("started again on the next request");
  });
});

describe("argumentTemplate", () => {
  it("uses the type of each required argument and skips optional ones", () => {
    const tool: ToolInfo = {
      name: "t", description: "", output_schema: null,
      input_schema: { properties: { a: { type: "string" }, n: { type: "integer" }, f: { type: "boolean" }, o: { type: "string" } }, required: ["a", "n", "f"] },
    };

    expect(JSON.parse(argumentTemplate(tool))).toEqual({ a: "", n: 0, f: false });
  });

  it("is an empty object without a schema", () => {
    expect(argumentTemplate({ name: "t", description: "", output_schema: null, input_schema: {} })).toBe("{}");
  });
});
