# the AI engine against the real GitHub server (in the same process) with fake GitHub answers
# and a fake Ollama: the model's tool calls go through the real MCP client, argument checks and tools

import asyncio

import httpx
import pytest
from fake_github import use_fake_github
from fake_ollama import FakeOllama, make_service, text_reply, tool_reply

import server
from ai_engine import AiEngine
from mcp_client import McpClient


def make_issue(number, created, **extra):
    issue = {
        "number": number, "title": f"Bug {number}", "state": "open",
        "html_url": f"https://github.com/octo/demo/issues/{number}",
        "user": {"login": "alice"}, "assignees": [], "labels": [{"name": "bug"}], "comments": 0,
        "created_at": created, "updated_at": "2026-02-01T00:00:00Z", "closed_at": None,
    }
    issue.update(extra)
    return issue


def ask(replies, questions, config=None):
    ollama = FakeOllama(replies)
    llm, http = make_service(ollama, **(config or {}))

    async def go():
        async with http, McpClient.for_server(server.mcp, name="github") as client:
            engine = AiEngine(client, llm)
            return [await engine.ask(q) for q in questions], engine

    results, engine = asyncio.run(go())
    return results, ollama, engine


def test_the_five_oldest_open_bugs_come_from_github_through_mcp(monkeypatch):
    seen = []
    items = [make_issue(n, f"2026-0{n}-01T00:00:00Z") for n in range(1, 6)]

    def github(request):
        seen.append(request)
        return httpx.Response(200, json=items)

    use_fake_github(monkeypatch, github)
    replies = [tool_reply(("get_issues_by_label", {"owner": "octo", "repo": "demo", "label": "bug", "limit": 5})), text_reply("The oldest is Bug 1.")]

    results, ollama, engine = ask(replies, ["Show me the five oldest open bugs in octo/demo."])

    result = results[0]
    assert result.answer == "The oldest is Bug 1."
    assert result.tools_used == ["get_issues_by_label"] and result.tool_executions[0].status == "ok"
    # the real GitHub data, not text from the model, is what went back to it
    tool_text = ollama.chats[1]["messages"][-1]["content"]
    assert "Bug 1" in tool_text and "Bug 5" in tool_text
    assert any("/repos/octo/demo/issues" in str(r.url) for r in seen)
    assert "get_issues_by_label" in engine.tool_names and "hello" in engine.tool_names


def test_two_tools_for_one_question(monkeypatch):
    def github(request):
        if request.url.path.endswith("/languages"):
            return httpx.Response(200, json={"Python": 900, "Shell": 100})
        return httpx.Response(200, json=[make_issue(7, "2026-03-01T00:00:00Z")])

    use_fake_github(monkeypatch, github)
    replies = [
        tool_reply(("get_repository_languages", {"owner": "octo", "repo": "demo"}), ("list_issues", {"owner": "octo", "repo": "demo", "limit": 1})),
        text_reply("Mostly Python, one open issue."),
    ]

    results, ollama, _ = ask(replies, ["Languages and the latest issue of octo/demo?"])

    assert results[0].tools_used == ["get_repository_languages", "list_issues"]
    assert "Python" in results[0].tool_executions[0].result_text
    assert results[0].tool_executions[0].data is not None


def test_an_empty_list_is_reported_as_empty(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(200, json=[]))
    replies = [tool_reply(("list_issues", {"owner": "octo", "repo": "demo"})), text_reply("There are no open issues.")]

    results, ollama, _ = ask(replies, ["Any open issues in octo/demo?"])

    assert "empty" in ollama.chats[1]["messages"][-1]["content"].lower()
    assert results[0].tool_executions[0].status == "ok"


def test_a_missing_repository_is_a_tool_error_the_model_can_explain(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(404, json={"message": "Not Found"}))
    replies = [tool_reply(("list_issues", {"owner": "octo", "repo": "nope"})), text_reply("That repository does not exist.")]

    results, ollama, _ = ask(replies, ["Issues of octo/nope?"])

    assert results[0].tool_executions[0].status == "tool_error"
    assert "not" in ollama.chats[1]["messages"][-1]["content"].lower()
    assert results[0].answer == "That repository does not exist."


def test_a_github_rate_limit_is_a_tool_error_without_the_token(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret_value_123")
    use_fake_github(monkeypatch, lambda request: httpx.Response(403, headers={"x-ratelimit-remaining": "0"}, json={"message": "API rate limit exceeded"}))
    replies = [tool_reply(("list_issues", {"owner": "octo", "repo": "demo"})), text_reply("GitHub is rate limiting me.")]

    results, ollama, _ = ask(replies, ["Issues of octo/demo?"])

    assert results[0].tool_executions[0].status == "tool_error"
    assert "ghp_secret_value_123" not in str([results[0].model_dump(), ollama.chats])


@pytest.mark.parametrize("arguments", [{"owner": "octo"}, {"owner": "octo", "repo": "demo", "limit": "many"}])
def test_the_client_refuses_bad_arguments_before_the_server_and_the_model_gets_the_reason(monkeypatch, arguments):
    asked = []
    use_fake_github(monkeypatch, lambda request: asked.append(request) or httpx.Response(200, json=[]))
    replies = [tool_reply(("list_issues", arguments)), text_reply("Let me fix that.")]

    results, ollama, _ = ask(replies, ["Issues?"])

    assert results[0].tool_executions[0].status == "invalid_arguments"
    assert asked == [] and ollama.chats[1]["messages"][-1]["role"] == "tool"


def test_a_value_the_server_rejects_comes_back_as_a_tool_error(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(200, json=[]))
    replies = [tool_reply(("list_issues", {"owner": "octo", "repo": "demo", "limit": 500})), text_reply("Limit too big.")]

    results, ollama, _ = ask(replies, ["Issues?"])

    # the model cannot get around the server's own limits
    assert results[0].tool_executions[0].status == "tool_error"
    assert "limit" in results[0].tool_executions[0].result_text.lower()


def test_a_follow_up_question_keeps_the_context(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(200, json=[make_issue(1, "2026-01-01T00:00:00Z")]))
    replies = [
        tool_reply(("list_issues", {"owner": "octo", "repo": "demo"})), text_reply("One open issue."),
        tool_reply(("list_issues", {"owner": "octo", "repo": "demo", "state": "closed"})), text_reply("Also one closed."),
    ]

    results, ollama, _ = ask(replies, ["Issues of octo/demo?", "And the closed ones?"])

    assert results[1].answer == "Also one closed."
    sent = [m.get("content") for m in ollama.chats[2]["messages"]]
    assert "Issues of octo/demo?" in sent and "One open issue." in sent
