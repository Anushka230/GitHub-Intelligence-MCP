import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { fail, mockBackend, ok, renderApp } from "./helpers";

const REPOS = [
  { name: "python-sdk", description: "The Python SDK", language: "Python", stars: 12345, private: false, fork: false, archived: false, updated_at: "2026-12-01T00:00:00Z", url: "https://github.com/o/python-sdk" },
  { name: "old-thing", description: null, language: null, stars: 2, private: false, fork: true, archived: true, updated_at: "2020-01-01T00:00:00Z", url: "https://github.com/o/old-thing" },
];
const DETAILS = {
  name: "octo/demo", description: "A demo repo", url: "https://github.com/octo/demo", language: "Python", stars: 7, forks: 2,
  open_issues_and_prs: 3, license: "MIT", topics: ["mcp", "ai"], default_branch: "main", created_at: "2025-01-01T00:00:00Z", last_pushed_at: "2026-12-01T00:00:00Z", archived: false,
};
const COUNTS = { repository: "octo/demo", issues_enabled: true, open: 4, closed: 9, total: 13 };
const ISSUE = { number: 1, title: "Bug one", state: "open", url: "https://github.com/octo/demo/issues/1", author: "alice", assignees: [], labels: ["bug"], comments: 2, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-02T00:00:00Z", closed_at: null };
const PR = { number: 5, title: "Add thing", state: "merged", draft: false, author: "bob", head: "feature", base: "main", labels: [], created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-02T00:00:00Z", closed_at: null, merged_at: "2026-01-03T00:00:00Z", url: "https://github.com/octo/demo/pull/5" };
const COMMIT = { sha: "abcdef0", message: "Fix the thing", author_name: "Max", author_login: "max", date: "2026-12-14T10:30:00Z", url: "https://github.com/octo/demo/commit/abcdef0" };

function repoBackend(overrides: Record<string, () => Response> = {}) {
  return mockBackend((call) => {
    const key = `${call.method} ${call.path}`;
    if (overrides[key]) return overrides[key]();
    if (call.path === "/repositories/octo/demo") return ok(DETAILS);
    if (call.path === "/repositories/octo/demo/issues/counts") return ok(COUNTS);
    if (call.path === "/repositories/octo/demo/issues") return ok([ISSUE]);
    if (call.path === "/repositories/octo/demo/pull-requests") return ok([PR]);
    if (call.path === "/repositories/octo/demo/commits") return ok([COMMIT]);
    return undefined;
  });
}

describe("repositories page", () => {
  it("lists the repositories of an owner", async () => {
    const { calls } = mockBackend((call) => (call.path === "/repositories" ? ok(REPOS) : undefined));
    renderApp("/repositories");

    await userEvent.type(screen.getByLabelText(/GitHub user, organization/), "modelcontextprotocol{Enter}");

    const row = (await screen.findByRole("link", { name: "python-sdk" })).closest("tr")!;
    expect(within(row).getByText("12,345")).toBeInTheDocument();
    expect(within(row).getByText("Python")).toBeInTheDocument();
    expect(screen.getByText("archived")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/repositories")?.params.get("owner")).toBe("modelcontextprotocol");
    expect(screen.getByRole("link", { name: "python-sdk" })).toHaveAttribute("href", "/repositories/modelcontextprotocol/python-sdk");
  });

  it("loads the owner from the address", async () => {
    const { calls } = mockBackend((call) => (call.path === "/repositories" ? ok(REPOS) : undefined));
    renderApp("/repositories?owner=octo");

    await screen.findByRole("link", { name: "python-sdk" });
    expect(calls.find((c) => c.path === "/repositories")?.params.get("owner")).toBe("octo");
  });

  it("goes straight to a repository when owner/repo or a GitHub link is typed", async () => {
    repoBackend();
    renderApp("/repositories");

    await userEvent.type(screen.getByLabelText(/GitHub user, organization/), "https://github.com/octo/demo{Enter}");

    expect(await screen.findByRole("heading", { name: "octo/demo" })).toBeInTheDocument();
  });

  it.each([["   "], ["bad name!"], ["a b/c"]])("refuses %j before asking the backend", async (text) => {
    const { calls } = mockBackend();
    renderApp("/repositories");

    await userEvent.type(screen.getByLabelText(/GitHub user, organization/), `${text}{Enter}`);

    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(calls.some((c) => c.path.startsWith("/repositories"))).toBe(false);
  });

  it("explains a missing user and can retry", async () => {
    mockBackend((call) => (call.path === "/repositories" ? fail(404, "github_not_found", "User or organization 'nobody' was not found.") : undefined));
    renderApp("/repositories?owner=nobody");

    expect(await screen.findByRole("alert")).toHaveTextContent("User or organization 'nobody' was not found.");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("says when an owner has no repositories", async () => {
    mockBackend((call) => (call.path === "/repositories" ? ok([]) : undefined));
    renderApp("/repositories?owner=empty");

    expect(await screen.findByText(/empty has no public repositories/)).toBeInTheDocument();
  });
});

describe("repository page", () => {
  it("shows the overview with the issue counts and the open issues", async () => {
    repoBackend();
    renderApp("/repositories/octo/demo");

    expect(await screen.findByText("A demo repo")).toBeInTheDocument();
    const overview = screen.getByRole("region", { name: "Overview" });
    expect(within(overview).getByText("MIT")).toBeInTheDocument();
    expect(await within(overview).findByText("Open issues")).toBeInTheDocument();
    expect(within(overview).getByText("9")).toBeInTheDocument();
    expect(within(overview).getByText("mcp")).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "#1 Bug one" })).toHaveAttribute("href", "https://github.com/octo/demo/issues/1");
  });

  it("asks for another issue state when it is changed", async () => {
    const { calls } = repoBackend();
    renderApp("/repositories/octo/demo");
    await screen.findByRole("link", { name: "#1 Bug one" });

    await userEvent.selectOptions(screen.getByLabelText("State"), "closed");

    await waitFor(() => expect(calls.filter((c) => c.path.endsWith("/issues")).map((c) => c.params.get("state"))).toEqual(["open", "closed"]));
  });

  it("switches to pull requests and commits", async () => {
    repoBackend();
    renderApp("/repositories/octo/demo");
    await screen.findByRole("link", { name: "#1 Bug one" });

    await userEvent.click(screen.getByRole("tab", { name: "Pull requests" }));
    expect(await screen.findByRole("link", { name: "#5 Add thing" })).toBeInTheDocument();
    expect(screen.getByText("merged")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: "Commits" }));
    expect(await screen.findByRole("link", { name: "Fix the thing" })).toBeInTheDocument();
    expect(screen.getByText("abcdef0")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Commits" })).toHaveAttribute("aria-selected", "true");
  });

  it("explains a repository that does not exist", async () => {
    mockBackend((call) => (call.path.startsWith("/repositories/octo/nope") ? fail(404, "github_not_found", "Repository 'octo/nope' was not found.") : undefined));
    renderApp("/repositories/octo/nope");

    expect((await screen.findAllByRole("alert"))[0]).toHaveTextContent("Repository 'octo/nope' was not found.");
    expect(screen.queryByRole("tab")).not.toBeInTheDocument();
  });

  it("shows a rate limit as an error with its reason", async () => {
    repoBackend({ "GET /repositories/octo/demo/issues": () => fail(429, "github_rate_limited", "GitHub rate limit reached. It resets in about 12 minutes.") });
    renderApp("/repositories/octo/demo");

    expect(await screen.findByRole("alert")).toHaveTextContent("It resets in about 12 minutes.");
  });

  it("says when there is nothing to list", async () => {
    mockBackend((call) => {
      if (call.path === "/repositories/octo/demo") return ok(DETAILS);
      if (call.path.endsWith("/counts")) return ok(COUNTS);
      return ok([]);
    });
    renderApp("/repositories/octo/demo");

    expect(await screen.findByText("No open issues.")).toBeInTheDocument();
  });
});
