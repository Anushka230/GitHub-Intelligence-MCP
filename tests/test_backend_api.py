# tests of every endpoint of the FastAPI backend
# real app and lifespan, real GitHub MCP server in the same process, SQLite in a temp folder,
# fake GitHub answers and a fake Ollama

import uuid

import httpx
import pytest
from backend_helpers import API, ISSUE, backend, github_answers, json_reply
from fake_ollama import FakeOllama, text_reply, tool_reply

REPO_RAW = {
    "full_name": "octo/demo", "description": "A demo", "html_url": "https://github.com/octo/demo", "language": "Python",
    "stargazers_count": 7, "forks_count": 2, "open_issues_count": 3, "license": {"spdx_id": "MIT"}, "topics": ["x"],
    "default_branch": "main", "created_at": "2025-01-01T00:00:00Z", "pushed_at": "2026-01-01T00:00:00Z", "archived": False,
}
LIST_REPO_RAW = {
    "name": "demo", "description": "d", "language": "Python", "stargazers_count": 5, "private": False, "fork": False,
    "archived": False, "updated_at": "2026-01-02T03:04:05Z", "html_url": "https://github.com/octo/demo",
}
COMMIT_RAW = {
    "sha": "abcdef0123456789abcdef0123456789abcdef01", "html_url": "https://github.com/octo/demo/commit/abcdef0",
    "commit": {"message": "Fix it\n\nlong", "author": {"name": "Max", "date": "2026-12-14T10:30:00Z"}}, "author": {"login": "max"},
}
PR_RAW = {
    "number": 5, "title": "PR 5", "state": "open", "draft": False, "user": {"login": "alice"},
    "html_url": "https://github.com/octo/demo/pull/5", "head": {"ref": "feature"}, "base": {"ref": "main"}, "labels": [],
    "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-02T00:00:00Z", "closed_at": None, "merged_at": None,
}


def assert_envelope_ok(response, status=200):
    body = response.json()
    assert response.status_code == status, body
    assert body["success"] is True and "error" not in body
    assert body["meta"]["request_id"] == response.headers["X-Request-ID"]
    return body


def assert_envelope_error(response, status, code):
    body = response.json()
    assert response.status_code == status, body
    assert body["success"] is False and "data" not in body
    assert body["error"]["code"] == code
    assert body["meta"]["request_id"] == response.headers["X-Request-ID"]
    return body["error"]


# ---- system ----

def test_health_reports_ok_with_version_and_uptime():
    with backend() as (client, _):
        body = assert_envelope_ok(client.get(f"{API}/health"))

    assert body["data"]["status"] == "ok" and body["data"]["version"] == "0.1.0" and body["data"]["uptime_seconds"] >= 0


def test_health_ai_asks_ollama_about_the_model():
    with backend() as (client, ollama):
        body = assert_envelope_ok(client.get(f"{API}/health/ai"))

    assert body["data"] == {**body["data"], "status": "ok", "model": "llama3.2:3b", "tool_support": True}
    assert len(ollama.shows) == 1


def test_health_ai_is_503_when_the_model_cannot_call_tools():
    with backend(ollama=FakeOllama([text_reply("x")], capabilities=["completion"])) as (client, _):
        response = client.get(f"{API}/health/ai")

    assert response.status_code == 503
    assert response.json()["success"] is False and response.json()["data"]["status"] == "down"
    assert "cannot call tools" in response.json()["data"]["detail"]


def test_health_ai_is_503_when_ollama_is_not_running():
    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    with backend(ollama=FakeOllama([text_reply("x")]), ) as (client, ollama):
        ollama.show_status = 500
        ollama.replies = [refuse]
        response = client.get(f"{API}/health/ai")

    assert response.status_code == 503 and response.json()["data"]["status"] == "down"


def test_health_mcp_lists_the_tool_count():
    with backend() as (client, _):
        body = assert_envelope_ok(client.get(f"{API}/health/mcp"))

    assert body["data"]["status"] == "ok" and body["data"]["connected"] is True and body["data"]["tool_count"] >= 20


# ---- chat ----

def test_chat_starts_a_conversation_and_stores_it():
    with backend([text_reply("Hello!")]) as (client, ollama):
        body = assert_envelope_ok(client.post(f"{API}/chat", json={"message": "  hi there  "}))
        data = body["data"]
        stored = client.get(f"{API}/chat/{data['conversation_id']}").json()["data"]

    assert data["answer"] == "Hello!" and data["tools_used"] == [] and data["metadata"]["model"] == "llama3.2:3b"
    uuid.UUID(data["conversation_id"])
    assert ollama.chats[0]["messages"][-1] == {"role": "user", "content": "hi there"}
    assert [m["role"] for m in stored["messages"]] == ["user", "assistant"]
    assert stored["title"] == "hi there" and stored["message_count"] == 2
    assert stored["messages"][1]["metadata"]["rounds"] == 1


def test_chat_runs_tools_and_returns_and_stores_the_executions(monkeypatch):
    github_answers(monkeypatch, json_reply([ISSUE]))
    replies = [tool_reply(("list_issues", {"owner": "octo", "repo": "demo", "limit": 1})), text_reply("One open issue: Bug 1.")]

    with backend(replies) as (client, ollama):
        data = assert_envelope_ok(client.post(f"{API}/chat", json={"message": "Open issues of octo/demo?"}))["data"]
        stored = client.get(f"{API}/chat/{data['conversation_id']}").json()["data"]

    assert data["answer"] == "One open issue: Bug 1." and data["tools_used"] == ["list_issues"]
    execution = data["tool_executions"][0]
    assert execution["status"] == "ok" and execution["arguments"] == {"owner": "octo", "repo": "demo", "limit": 1}
    assert "Bug 1" in execution["result_text"]
    assert "Bug 1" in ollama.chats[1]["messages"][-1]["content"]  # the model got the real GitHub data
    assert stored["messages"][1]["tool_executions"] == data["tool_executions"]


def test_chat_continues_a_conversation_with_its_earlier_messages():
    with backend([text_reply("first answer"), text_reply("second answer")]) as (client, ollama):
        first = client.post(f"{API}/chat", json={"message": "first?"}).json()["data"]
        second = client.post(f"{API}/chat", json={"message": "second?", "conversation_id": first["conversation_id"]}).json()["data"]
        stored = client.get(f"{API}/chat/{first['conversation_id']}").json()["data"]

    assert second["conversation_id"] == first["conversation_id"]
    assert [m["content"] for m in ollama.chats[1]["messages"]][1:] == ["first?", "first answer", "second?"]
    assert [m["content"] for m in stored["messages"]] == ["first?", "first answer", "second?", "second answer"]


def test_conversations_are_kept_apart():
    with backend([text_reply("a"), text_reply("b")]) as (client, ollama):
        client.post(f"{API}/chat", json={"message": "one"})
        client.post(f"{API}/chat", json={"message": "two"})

    assert [m["content"] for m in ollama.chats[1]["messages"]][1:] == ["two"]


def test_conversations_survive_a_restart(tmp_path):
    with backend([text_reply("kept")], directory=tmp_path) as (client, _):
        conversation_id = client.post(f"{API}/chat", json={"message": "remember me"}).json()["data"]["conversation_id"]

    with backend(directory=tmp_path) as (client, _):
        data = client.get(f"{API}/chat/{conversation_id}").json()["data"]

    assert [m["content"] for m in data["messages"]] == ["remember me", "kept"]


def test_chat_with_an_unknown_conversation_is_404_and_asks_nothing():
    with backend() as (client, ollama):
        error = assert_envelope_error(client.post(f"{API}/chat", json={"message": "hi", "conversation_id": str(uuid.uuid4())}), 404, "conversation_not_found")

    assert "does not exist" in error["message"] and ollama.chats == []


@pytest.mark.parametrize("body", [
    {}, {"message": ""}, {"message": "   "}, {"message": 5}, {"message": "hi", "conversation_id": "not-a-uuid"}, {"message": None},
])
def test_chat_validation_failures_are_422_with_field_names(body):
    with backend() as (client, ollama):
        error = assert_envelope_error(client.post(f"{API}/chat", json=body), 422, "validation_error")

    assert error["details"] and all({"field", "message"} == set(d) for d in error["details"])
    assert ollama.chats == []


def test_a_validation_error_never_echoes_the_submitted_value():
    with backend() as (client, _):
        response = client.post(f"{API}/chat", json={"message": "hi", "conversation_id": "secret-looking-value-123"})

    assert response.status_code == 422 and "secret-looking-value-123" not in response.text


def test_chat_message_longer_than_the_setting_is_422():
    with backend(max_message_chars=20) as (client, ollama):
        error = assert_envelope_error(client.post(f"{API}/chat", json={"message": "x" * 21}), 422, "message_too_long")

    assert "20" in error["message"] and ollama.chats == []


def test_chat_with_broken_json_is_422():
    with backend() as (client, _):
        response = client.post(f"{API}/chat", content="{oops", headers={"Content-Type": "application/json"})

    assert_envelope_error(response, 422, "validation_error")


def test_history_lists_conversations_newest_first_with_paging():
    with backend([text_reply("a")]) as (client, _):
        ids = [client.post(f"{API}/chat", json={"message": f"question {n}"}).json()["data"]["conversation_id"] for n in range(3)]
        first_page = assert_envelope_ok(client.get(f"{API}/chat/history", params={"limit": 2}))
        second_page = client.get(f"{API}/chat/history", params={"limit": 2, "offset": 2}).json()

    assert [c["id"] for c in first_page["data"]] == [ids[2], ids[1]]
    assert first_page["meta"]["total"] == 3 and first_page["meta"]["limit"] == 2 and first_page["meta"]["offset"] == 0
    assert [c["id"] for c in second_page["data"]] == [ids[0]]
    assert first_page["data"][0]["message_count"] == 2 and first_page["data"][0]["title"] == "question 2"


def test_history_with_nothing_stored_is_an_empty_list():
    with backend() as (client, _):
        body = assert_envelope_ok(client.get(f"{API}/chat/history"))

    assert body["data"] == [] and body["meta"]["total"] == 0


def test_a_continued_conversation_moves_to_the_top_of_the_history():
    with backend([text_reply("a")]) as (client, _):
        old = client.post(f"{API}/chat", json={"message": "old"}).json()["data"]["conversation_id"]
        new = client.post(f"{API}/chat", json={"message": "new"}).json()["data"]["conversation_id"]
        client.post(f"{API}/chat", json={"message": "again", "conversation_id": old})
        order = [c["id"] for c in client.get(f"{API}/chat/history").json()["data"]]

    assert order == [old, new]


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"limit": "x"}])
def test_history_validates_paging(params):
    with backend() as (client, _):
        assert_envelope_error(client.get(f"{API}/chat/history", params=params), 422, "validation_error")


def test_unknown_conversation_is_404():
    with backend() as (client, _):
        assert_envelope_error(client.get(f"{API}/chat/{uuid.uuid4()}"), 404, "conversation_not_found")


def test_conversation_id_that_is_not_a_uuid_is_422():
    with backend() as (client, _):
        assert_envelope_error(client.get(f"{API}/chat/abc"), 422, "validation_error")


# ---- repositories ----

def test_repository_details(monkeypatch):
    github_answers(monkeypatch, json_reply(REPO_RAW))

    with backend() as (client, _):
        body = assert_envelope_ok(client.get(f"{API}/repositories/octo/demo"))

    assert body["data"]["name"] == "octo/demo" and body["data"]["stars"] == 7 and body["data"]["license"] == "MIT"


def test_repositories_of_an_owner_with_limit_and_sort(monkeypatch):
    seen = []
    github_answers(monkeypatch, lambda request: seen.append(request) or httpx.Response(200, json=[LIST_REPO_RAW]))

    with backend() as (client, _):
        body = assert_envelope_ok(client.get(f"{API}/repositories", params={"owner": "octo", "limit": 5, "sort": "name"}))

    assert body["data"][0]["name"] == "demo" and body["meta"]["limit"] == 5
    assert "/users/octo/repos" in str(seen[0].url) or "/orgs/octo/repos" in str(seen[0].url)


def test_repositories_without_an_owner_need_the_backends_token(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    github_answers(monkeypatch, json_reply([LIST_REPO_RAW]))

    with backend() as (client, _):
        assert_envelope_error(client.get(f"{API}/repositories"), 503, "github_token_missing")


def test_repositories_without_an_owner_list_those_of_the_token(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_test_token_value")
    seen = []
    github_answers(monkeypatch, lambda request: seen.append(request) or httpx.Response(200, json=[LIST_REPO_RAW]))

    with backend() as (client, _):
        response = client.get(f"{API}/repositories")

    assert_envelope_ok(response)
    assert "/user/repos" in str(seen[0].url)
    assert "ghp_test_token_value" not in response.text and "ghp_test_token_value" not in str(dict(response.headers))


def test_issues(monkeypatch):
    seen = []
    github_answers(monkeypatch, lambda request: seen.append(request) or httpx.Response(200, json=[ISSUE]))

    with backend() as (client, _):
        body = assert_envelope_ok(client.get(f"{API}/repositories/octo/demo/issues", params={"state": "closed", "limit": 3}))

    assert body["data"][0]["number"] == 1 and body["data"][0]["labels"] == ["bug"] and body["meta"]["limit"] == 3
    assert seen[0].url.params["state"] == "closed"


def test_issue_counts(monkeypatch):
    def handler(request):
        if request.url.path.startswith("/repos/"):
            return httpx.Response(200, json={"open_issues_count": 5, "has_issues": True})
        total = 4 if "state:open" in request.url.params["q"] else 9
        return httpx.Response(200, json={"total_count": total, "incomplete_results": False, "items": []})

    github_answers(monkeypatch, handler)

    with backend() as (client, _):
        body = assert_envelope_ok(client.get(f"{API}/repositories/octo/demo/issues/counts"))

    assert (body["data"]["open"], body["data"]["closed"], body["data"]["total"]) == (4, 9, 13)


def test_pull_requests(monkeypatch):
    github_answers(monkeypatch, json_reply([PR_RAW]))

    with backend() as (client, _):
        body = assert_envelope_ok(client.get(f"{API}/repositories/octo/demo/pull-requests", params={"state": "all", "limit": 50}))

    assert body["data"][0]["head"] == "feature" and body["data"][0]["state"] == "open"


def test_commits(monkeypatch):
    github_answers(monkeypatch, json_reply([COMMIT_RAW]))

    with backend() as (client, _):
        body = assert_envelope_ok(client.get(f"{API}/repositories/octo/demo/commits", params={"limit": 1}))

    assert body["data"][0]["sha"] == "abcdef0" and body["data"][0]["message"] == "Fix it" and body["data"][0]["author_login"] == "max"


@pytest.mark.parametrize("path", [
    "/repositories/octo/demo", "/repositories/octo/demo/issues", "/repositories/octo/demo/issues/counts",
    "/repositories/octo/demo/pull-requests", "/repositories/octo/demo/commits",
])
def test_a_missing_repository_is_404_on_every_repository_endpoint(monkeypatch, path):
    github_answers(monkeypatch, json_reply({"message": "Not Found"}, 404))

    with backend() as (client, _):
        error = assert_envelope_error(client.get(f"{API}{path}"), 404, "github_not_found")

    assert "octo/demo" in error["message"]


def test_github_rate_limit_is_429(monkeypatch):
    github_answers(monkeypatch, json_reply({"message": "API rate limit exceeded"}, 403, {"x-ratelimit-remaining": "0"}))

    with backend() as (client, _):
        error = assert_envelope_error(client.get(f"{API}/repositories/octo/demo/issues"), 429, "github_rate_limited")

    assert "rate limit" in error["message"].lower()


def test_github_unreachable_is_502(monkeypatch):
    def down(request):
        raise httpx.ConnectError("no network", request=request)

    github_answers(monkeypatch, down)

    with backend() as (client, _):
        assert_envelope_error(client.get(f"{API}/repositories/octo/demo/commits"), 502, "github_unavailable")


def test_a_bad_token_is_502_without_blaming_the_caller(monkeypatch):
    github_answers(monkeypatch, json_reply({"message": "Bad credentials"}, 401))

    with backend() as (client, _):
        error = assert_envelope_error(client.get(f"{API}/repositories/octo/demo"), 502, "github_auth_failed")

    assert "GITHUB_TOKEN" not in error["message"]


@pytest.mark.parametrize("path, params", [
    ("/repositories/octo/demo/issues", {"limit": 31}),
    ("/repositories/octo/demo/issues", {"limit": 0}),
    ("/repositories/octo/demo/issues", {"state": "everything"}),
    ("/repositories/octo/demo/pull-requests", {"limit": 101}),
    ("/repositories/octo/demo/pull-requests", {"state": "merged"}),
    ("/repositories/octo/demo/commits", {"limit": 31}),
    ("/repositories", {"limit": 101}),
    ("/repositories", {"sort": "stars"}),
    ("/repositories", {"owner": "bad owner!"}),
    ("/repositories/bad owner/demo", {}),
    ("/repositories/octo/de%20mo", {}),
    ("/repositories/octo/" + "x" * 101, {}),
])
def test_repository_endpoints_validate_before_any_call_to_github(monkeypatch, path, params):
    asked = []
    github_answers(monkeypatch, lambda request: asked.append(request) or httpx.Response(200, json=[]))

    with backend() as (client, _):
        assert_envelope_error(client.get(f"{API}{path}", params=params), 422, "validation_error")

    assert asked == []


# ---- MCP ----

def test_mcp_tools_lists_names_descriptions_and_schemas():
    with backend() as (client, _):
        body = assert_envelope_ok(client.get(f"{API}/mcp/tools"))

    by_name = {t["name"]: t for t in body["data"]}
    assert "list_issues" in by_name and body["meta"]["total"] == len(body["data"]) >= 20
    assert by_name["list_issues"]["description"] and by_name["list_issues"]["input_schema"]["properties"]["owner"]


def test_mcp_tool_can_be_executed_directly(monkeypatch):
    github_answers(monkeypatch, json_reply([ISSUE]))

    with backend() as (client, ollama):
        body = assert_envelope_ok(client.post(f"{API}/mcp/tools/list_issues/execute", json={"arguments": {"owner": "octo", "repo": "demo"}}))

    assert body["data"]["tool"] == "list_issues" and body["data"]["is_error"] is False
    assert body["data"]["data"][0]["title"] == "Bug 1" and body["data"]["duration_ms"] >= 0
    assert ollama.chats == []  # no model involved


def test_a_tool_that_reports_a_failure_returns_200_with_is_error(monkeypatch):
    github_answers(monkeypatch, json_reply({"message": "Not Found"}, 404))

    with backend() as (client, _):
        body = assert_envelope_ok(client.post(f"{API}/mcp/tools/list_issues/execute", json={"arguments": {"owner": "octo", "repo": "nope"}}))

    assert body["data"]["is_error"] is True and "nope" in body["data"]["text"]


def test_executing_an_unknown_tool_is_404():
    with backend() as (client, _):
        assert_envelope_error(client.post(f"{API}/mcp/tools/does_not_exist/execute", json={}), 404, "tool_not_found")


@pytest.mark.parametrize("arguments", [{}, {"owner": "octo"}, {"owner": "octo", "repo": "demo", "limit": "many"}, {"owner": 5, "repo": "demo"}])
def test_executing_with_bad_arguments_is_422_before_the_server(monkeypatch, arguments):
    asked = []
    github_answers(monkeypatch, lambda request: asked.append(request) or httpx.Response(200, json=[]))

    with backend() as (client, _):
        assert_envelope_error(client.post(f"{API}/mcp/tools/list_issues/execute", json={"arguments": arguments}), 422, "invalid_tool_arguments")

    assert asked == []


@pytest.mark.parametrize("name", ["create_issue", "delete_branch", "merge_pull_request"])
def test_write_tools_cannot_be_executed_through_the_api(name):
    with backend() as (client, _):
        assert_envelope_error(client.post(f"{API}/mcp/tools/{name}/execute", json={}), 403, "tool_not_allowed")


@pytest.mark.parametrize("body", [{"arguments": "x"}, {"arguments": [1]}])
def test_execute_body_is_validated(body):
    with backend() as (client, _):
        assert_envelope_error(client.post(f"{API}/mcp/tools/list_issues/execute", json=body), 422, "validation_error")


def test_a_value_the_server_refuses_comes_back_as_a_tool_error(monkeypatch):
    github_answers(monkeypatch, json_reply([]))

    with backend() as (client, _):
        body = assert_envelope_ok(client.post(f"{API}/mcp/tools/list_issues/execute", json={"arguments": {"owner": "octo", "repo": "demo", "limit": 500}}))

    assert body["data"]["is_error"] is True and "limit" in body["data"]["text"]


# ---- envelope, request id, CORS, docs, secrets ----

def test_unknown_path_and_wrong_method_use_the_error_envelope():
    with backend() as (client, _):
        assert_envelope_error(client.get(f"{API}/nothing-here"), 404, "not_found")
        assert_envelope_error(client.put(f"{API}/chat/history"), 405, "method_not_allowed")


def test_a_request_id_from_the_caller_is_kept_and_an_odd_one_is_replaced():
    with backend() as (client, _):
        kept = client.get(f"{API}/health", headers={"X-Request-ID": "front-end-123"})
        replaced = client.get(f"{API}/health", headers={"X-Request-ID": "bad id with spaces\t"})

    assert kept.headers["X-Request-ID"] == "front-end-123" and kept.json()["meta"]["request_id"] == "front-end-123"
    assert replaced.headers["X-Request-ID"] != "bad id with spaces\t" and len(replaced.headers["X-Request-ID"]) == 32


def test_cors_allows_the_frontend_origin_only():
    with backend() as (client, _):
        allowed = client.options(f"{API}/chat", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
        other = client.options(f"{API}/chat", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"})
        simple = client.get(f"{API}/health", headers={"Origin": "http://localhost:5173"})
        error = client.get(f"{API}/nothing", headers={"Origin": "http://localhost:5173"})

    assert allowed.status_code == 200 and allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "access-control-allow-origin" not in other.headers
    assert simple.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert error.status_code == 404 and error.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "access-control-allow-credentials" not in allowed.headers


def test_swagger_ui_and_openapi_document_every_endpoint():
    with backend() as (client, _):
        docs = client.get("/docs")
        schema = client.get("/openapi.json").json()

    assert docs.status_code == 200 and "swagger" in docs.text.lower()
    paths = schema["paths"]
    expected = {
        ("post", "/api/v1/chat"), ("get", "/api/v1/chat/history"), ("get", "/api/v1/chat/{conversation_id}"),
        ("get", "/api/v1/repositories"), ("get", "/api/v1/repositories/{owner}/{repo}"),
        ("get", "/api/v1/repositories/{owner}/{repo}/issues"), ("get", "/api/v1/repositories/{owner}/{repo}/issues/counts"),
        ("get", "/api/v1/repositories/{owner}/{repo}/pull-requests"), ("get", "/api/v1/repositories/{owner}/{repo}/commits"),
        ("get", "/api/v1/mcp/tools"), ("post", "/api/v1/mcp/tools/{tool_name}/execute"),
        ("get", "/api/v1/health"), ("get", "/api/v1/health/ai"), ("get", "/api/v1/health/mcp"),
            ("get", "/api/v1/auth/status"), ("patch", "/api/v1/chat/{conversation_id}"), ("delete", "/api/v1/chat/{conversation_id}"),
    }
    assert {(m, p) for p, item in paths.items() for m in item if m in ("get", "post", "patch", "delete")} == expected
    assert all(item[m]["summary"] for p, item in paths.items() for m in item)


def test_docs_can_be_switched_off():
    with backend(docs_enabled=False) as (client, _):
        assert client.get("/docs").status_code == 404 and client.get("/openapi.json").status_code == 404


def test_the_github_token_is_never_in_any_response_or_stored(monkeypatch, tmp_path):
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_super_secret_token_9999")
    github_answers(monkeypatch, json_reply([ISSUE]))
    replies = [tool_reply(("list_issues", {"owner": "octo", "repo": "demo"})), text_reply("done")]

    with backend(replies, directory=tmp_path) as (client, ollama):
        texts = [
            client.get(f"{API}/repositories/octo/demo/issues").text,
            client.get(f"{API}/mcp/tools").text,
            client.get(f"{API}/health/mcp").text,
            client.post(f"{API}/chat", json={"message": "issues?"}).text,
            client.get(f"{API}/chat/history").text,
        ]
        sent_to_model = str(ollama.chats)

    assert all("ghp_super_secret_token_9999" not in t for t in texts) and "ghp_super_secret_token_9999" not in sent_to_model
    assert b"ghp_super_secret_token_9999" not in (tmp_path / "test.db").read_bytes()
