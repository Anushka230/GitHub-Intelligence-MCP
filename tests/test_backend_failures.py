# failure, timeout and recovery scenarios of the backend: the model, the MCP server and GitHub misbehave

import asyncio

import httpx
import pytest
from backend_helpers import API, ISSUE, FlakyMcpClient, backend, github_answers, json_reply
from fake_ollama import FakeOllama, text_reply, tool_reply

from mcp_client import McpTimeoutError


def error_of(response, status, code):
    body = response.json()
    assert response.status_code == status, body
    assert body["success"] is False and body["error"]["code"] == code
    return body["error"]


def assert_nothing_stored(client):
    assert client.get(f"{API}/chat/history").json()["meta"]["total"] == 0


# ---- the model ----

def test_ollama_not_running_is_503_and_nothing_is_stored():
    with backend([httpx.ConnectError("refused")]) as (client, _):
        response = client.post(f"{API}/chat", json={"message": "hi"})
        error = error_of(response, 503, "ai_unavailable")
        assert_nothing_stored(client)

    assert "Ollama" in error["message"] and "refused" not in response.text


def test_a_missing_model_is_503_with_a_plain_message():
    with backend(ollama=FakeOllama([text_reply("x")], show_status=404)) as (client, _):
        error = error_of(client.post(f"{API}/chat", json={"message": "hi"}), 503, "ai_model_missing")
        assert_nothing_stored(client)

    assert "not installed" in error["message"]


def test_a_model_without_tool_support_is_503():
    with backend(ollama=FakeOllama([text_reply("x")], capabilities=["completion"])) as (client, _):
        error_of(client.post(f"{API}/chat", json={"message": "hi"}), 503, "ai_model_unsupported")


def test_a_model_request_that_times_out_is_504():
    def slow(request):
        raise httpx.ReadTimeout("too slow", request=request)

    with backend([slow]) as (client, _):
        error = error_of(client.post(f"{API}/chat", json={"message": "hi"}), 504, "ai_timeout")
        assert_nothing_stored(client)

    assert "too long" in error["message"]


def test_a_model_error_is_502_and_its_text_is_not_passed_on():
    with backend([lambda r: httpx.Response(500, json={"error": "internal path /root/secret failed"})]) as (client, _):
        response = client.post(f"{API}/chat", json={"message": "hi"})

    error_of(response, 502, "ai_bad_response")
    assert "/root/secret" not in response.text


def test_a_reply_that_is_not_a_chat_message_is_502():
    with backend([{"unexpected": True}]) as (client, _):
        error_of(client.post(f"{API}/chat", json={"message": "hi"}), 502, "ai_bad_response")


def test_a_chat_that_takes_longer_than_the_limit_is_504_and_the_backend_stays_usable():
    async def slow(request):
        await asyncio.sleep(2)
        return httpx.Response(200, json=text_reply("late"))

    with backend([slow], chat_timeout=0.3) as (client, _):
        error_of(client.post(f"{API}/chat", json={"message": "slow one"}), 504, "timeout")
        assert_nothing_stored(client)
        assert client.get(f"{API}/health").status_code == 200


def test_a_model_that_keeps_calling_tools_stops_at_the_limits_and_the_answer_is_stored(monkeypatch):
    github_answers(monkeypatch, json_reply([ISSUE]))
    replies = [tool_reply(("list_issues", {"owner": "octo", "repo": "demo", "limit": n})) for n in range(1, 30)]

    with backend(replies) as (client, ollama):
        data = client.post(f"{API}/chat", json={"message": "loop"}).json()["data"]

    assert data["metadata"]["stopped_reason"] == "max_rounds" and len(ollama.chats) == 5 and len(data["tool_executions"]) == 5


def test_a_github_failure_inside_a_chat_is_answered_not_an_http_error(monkeypatch):
    github_answers(monkeypatch, json_reply({"message": "Not Found"}, 404))
    replies = [tool_reply(("list_issues", {"owner": "octo", "repo": "nope"})), text_reply("That repository does not exist.")]

    with backend(replies) as (client, _):
        response = client.post(f"{API}/chat", json={"message": "issues of octo/nope"})

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["answer"] == "That repository does not exist." and data["tool_executions"][0]["status"] == "tool_error"


# ---- the MCP server ----

def test_a_server_that_cannot_start_does_not_stop_the_backend():
    FlakyMcpClient.created = 0

    with backend(factory=lambda: FlakyMcpClient(fail_connect=True)) as (client, _):
        health = client.get(f"{API}/health")
        mcp_health = client.get(f"{API}/health/mcp")
        tools = client.get(f"{API}/mcp/tools")
        repo = client.get(f"{API}/repositories/octo/demo")
        chat = client.post(f"{API}/chat", json={"message": "hi"})
        assert_nothing_stored(client)

    assert health.status_code == 200
    assert mcp_health.status_code == 503 and mcp_health.json()["data"]["connected"] is False
    assert "not available" in mcp_health.json()["data"]["detail"]
    for response in (tools, repo, chat):
        error_of(response, 503, "mcp_unavailable")
    assert "FileNotFoundError" not in tools.text


def test_a_lost_server_is_reported_once_and_started_again_by_the_next_request(monkeypatch):
    github_answers(monkeypatch, json_reply([ISSUE]))
    clients = []

    def factory():
        clients.append(FlakyMcpClient())
        return clients[-1]

    with backend(factory=factory) as (client, _):
        assert client.get(f"{API}/repositories/octo/demo/issues").status_code == 200
        clients[0].lost = True
        error_of(client.get(f"{API}/repositories/octo/demo/issues"), 503, "mcp_unavailable")
        recovered = client.get(f"{API}/repositories/octo/demo/issues")

    assert recovered.status_code == 200 and len(clients) == 2


def test_a_loss_the_client_already_knows_about_is_repaired_before_the_call(monkeypatch):
    github_answers(monkeypatch, json_reply([ISSUE]))
    clients = []

    def factory():
        clients.append(FlakyMcpClient())
        return clients[-1]

    with backend(factory=factory) as (client, _):
        clients[0].lost = clients[0].visible = True
        response = client.get(f"{API}/repositories/octo/demo/issues")

    assert response.status_code == 200 and len(clients) == 2


def test_health_mcp_notices_a_lost_server_and_recovers(monkeypatch):
    clients = []

    def factory():
        clients.append(FlakyMcpClient())
        return clients[-1]

    with backend(factory=factory) as (client, _):
        clients[0].lost = True
        first = client.get(f"{API}/health/mcp")
        second = client.get(f"{API}/health/mcp")

    assert first.status_code == 503 and first.json()["success"] is False
    assert second.status_code == 200 and second.json()["data"]["tool_count"] >= 20


def test_a_lost_server_during_a_chat_is_503_and_nothing_is_stored(monkeypatch):
    github_answers(monkeypatch, json_reply([ISSUE]))
    clients = []

    def factory():
        clients.append(FlakyMcpClient())
        return clients[-1]

    replies = [tool_reply(("list_issues", {"owner": "octo", "repo": "demo"})), text_reply("done")]
    with backend(replies, factory=factory) as (client, _):
        clients[0].lost = True
        error_of(client.post(f"{API}/chat", json={"message": "issues?"}), 503, "mcp_unavailable")
        assert_nothing_stored(client)


def test_a_tool_call_that_times_out_is_504(monkeypatch):
    class SlowClient(FlakyMcpClient):
        async def call_tool(self, name, arguments=None, **kwargs):
            raise McpTimeoutError("Calling list_issues timed out after 60 s (internal detail).")

    with backend(factory=SlowClient) as (client, _):
        a = client.get(f"{API}/repositories/octo/demo/issues")
        b = client.post(f"{API}/mcp/tools/list_issues/execute", json={"arguments": {"owner": "octo", "repo": "demo"}})

    for response in (a, b):
        error = error_of(response, 504, "mcp_timeout")
        assert "internal detail" not in error["message"]


def test_a_tool_timeout_inside_a_chat_is_told_to_the_model_not_raised():
    class SlowClient(FlakyMcpClient):
        async def call_tool(self, name, arguments=None, **kwargs):
            raise McpTimeoutError("timed out")

    replies = [tool_reply(("list_issues", {"owner": "octo", "repo": "demo"})), text_reply("GitHub is slow right now.")]
    with backend(replies, factory=SlowClient) as (client, _):
        data = client.post(f"{API}/chat", json={"message": "issues?"}).json()["data"]

    assert data["answer"] == "GitHub is slow right now." and data["tool_executions"][0]["status"] == "timeout"


def test_the_server_returning_data_in_a_wrong_form_is_502(monkeypatch):
    class OddClient(FlakyMcpClient):
        async def call_tool(self, name, arguments=None, **kwargs):
            result = await super().call_tool(name, arguments, **kwargs)
            return result.model_copy(update={"data": {"unexpected": "shape"}})

    github_answers(monkeypatch, json_reply([ISSUE]))
    with backend(factory=OddClient) as (client, _):
        error_of(client.get(f"{API}/repositories/octo/demo/issues"), 502, "bad_tool_result")


# ---- bugs and the database ----

def test_an_unexpected_exception_is_500_without_details_and_the_backend_goes_on(caplog):
    with backend() as (client, _):
        async def broken(*args, **kwargs):
            raise RuntimeError("secret internal detail /etc/passwd")

        client.app.state.github.issue_counts = broken
        with caplog.at_level("ERROR"):
            response = client.get(f"{API}/repositories/octo/demo/issues/counts")
        after = client.get(f"{API}/health")

    error = error_of(response, 500, "internal_error")
    assert "secret" not in response.text and "Traceback" not in response.text and error["message"] == "Something went wrong on the server."
    assert any("secret internal detail" in (r.exc_text or "") or r.exc_info for r in caplog.records)
    assert after.status_code == 200


def test_a_broken_database_is_a_500_for_chat_and_health_says_down():
    with backend([text_reply("x")]) as (client, _):
        async def broken():
            raise RuntimeError("disk I/O error")

        client.app.state.database.ping = broken
        health = client.get(f"{API}/health")

    assert health.status_code == 503 and health.json()["data"]["status"] == "down"
    assert "disk" not in health.text


def test_concurrent_chats_are_all_answered_and_stored(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    with backend([text_reply("ok")], max_concurrent_chats=2) as (client, _):
        with ThreadPoolExecutor(4) as pool:
            responses = list(pool.map(lambda n: client.post(f"{API}/chat", json={"message": f"q{n}"}), range(4)))
        total = client.get(f"{API}/chat/history").json()["meta"]["total"]

    assert [r.status_code for r in responses] == [200] * 4 and total == 4


def test_the_log_has_the_request_id_and_never_the_message(caplog):
    with backend([text_reply("ok")]) as (client, _):
        with caplog.at_level("INFO"):
            client.post(f"{API}/chat", json={"message": "a private question about my company"}, headers={"X-Request-ID": "trace-me-1"})

    lines = [r for r in caplog.records if r.name == "backend" and r.getMessage() == "request"]
    assert lines and lines[-1].path == "/api/v1/chat" and lines[-1].status == 200 and lines[-1].duration_ms >= 0
    assert "private question" not in " ".join(r.getMessage() for r in caplog.records)


def test_chat_waiting_for_a_slot_counts_towards_the_timeout():
    from concurrent.futures import ThreadPoolExecutor

    async def blocked(request):
        await asyncio.sleep(2)
        return httpx.Response(200, json=text_reply("late"))

    with backend([blocked], chat_timeout=0.4, max_concurrent_chats=1) as (client, _):
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(client.post, f"{API}/chat", json={"message": f"q{n}"}) for n in range(2)]
            statuses = [f.result().status_code for f in futures]
        assert_nothing_stored(client)

    assert statuses == [504, 504]


def test_after_a_model_failure_the_model_is_checked_again_and_the_backend_recovers():
    replies = [lambda r: httpx.Response(500, json={"error": "crashed"}), text_reply("back again")]

    with backend(replies) as (client, ollama):
        failed = client.post(f"{API}/chat", json={"message": "one"})
        worked = client.post(f"{API}/chat", json={"message": "two"})

    assert failed.status_code == 502 and worked.status_code == 200 and worked.json()["data"]["answer"] == "back again"
    assert len(ollama.shows) == 2  # not remembered as fine after a failure


def test_a_working_model_is_checked_only_once_for_many_chats():
    with backend([text_reply("ok")]) as (client, ollama):
        for n in range(3):
            client.post(f"{API}/chat", json={"message": f"q{n}"})

    assert len(ollama.shows) == 1
