# tests of the command line chat (chat.py): main(), one-shot and interactive mode, errors on the way
# a fake Ollama (httpx.MockTransport) and a fake MCP client are used, so nothing real is started

import asyncio
import json

import httpx
import pytest

import chat
from fake_ollama import FakeMCP, make_tool, text_reply, tool_call_reply
from mcp_client import McpConnectionError, McpTimeoutError
from mcp_client.servers import PROJECT_ROOT

REAL_ASYNC_CLIENT = httpx.AsyncClient


class FakeClientFactory:
    # replaces McpClient, remembers how the server was configured
    def __init__(self, tools, connect_error=None):
        self.tools = tools
        self.connect_error = connect_error
        self.started_with = []
        self.mcp = FakeMCP()

    def __call__(self, config):
        self.started_with.append(config)
        return self

    async def __aenter__(self):
        if self.connect_error is not None:
            raise self.connect_error
        return self

    async def __aexit__(self, *exc):
        return False

    async def list_tools(self):
        return self.tools

    async def call_tool(self, name, args):
        return await self.mcp.call_tool(name, args)


def run_main(monkeypatch, argv=(), typed=(), handler=None, connect_error=None, mcp=None):
    # argv: words after "chat.py"; typed: what the user types in interactive mode
    requests = []
    replies = iter(typed)

    def default_handler(request):
        return httpx.Response(200, json=text_reply("the answer"))

    def recording_handler(request):
        requests.append(json.loads(request.content))
        return (handler or default_handler)(request)

    def fake_http(**kwargs):
        return REAL_ASYNC_CLIENT(transport=httpx.MockTransport(recording_handler), **kwargs)

    factory = FakeClientFactory([make_tool("get_repo_summary"), make_tool("search_issues")], connect_error)
    if mcp is not None:
        factory.mcp = mcp
    monkeypatch.setattr(chat, "McpClient", factory)
    monkeypatch.setattr(chat.httpx, "AsyncClient", fake_http)
    monkeypatch.setattr(chat.sys, "argv", ["chat.py", *argv])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(replies))

    code = asyncio.run(chat.main())
    return code, requests, factory


def test_one_shot_prints_the_answer_and_returns_zero(monkeypatch, capsys):
    code, requests, _ = run_main(monkeypatch, argv=["how", "many", "stars?"])

    assert code == 0
    assert "the answer" in capsys.readouterr().out
    assert requests[0]["messages"][-1] == {"role": "user", "content": "how many stars?"}


def test_one_shot_does_not_print_the_interactive_banner(monkeypatch, capsys):
    run_main(monkeypatch, argv=["hi"])

    assert "Loaded tools" not in capsys.readouterr().out


def test_one_shot_ollama_error_prints_the_message_and_returns_one(monkeypatch, capsys):
    def handler(request):
        return httpx.Response(404, json={"error": "model 'llama3.2:3b' not found"})

    code, _, _ = run_main(monkeypatch, argv=["hi"], handler=handler)

    out = capsys.readouterr().out
    assert code == 1
    assert "model 'llama3.2:3b' not found" in out
    assert "ollama pull" in out


def test_interactive_lists_the_tools_and_quits_on_an_empty_line(monkeypatch, capsys):
    code, requests, _ = run_main(monkeypatch, typed=[""])

    out = capsys.readouterr().out
    assert code == 0
    assert "Loaded tools: get_repo_summary, search_issues" in out
    assert requests == []


def test_interactive_line_with_only_spaces_also_quits(monkeypatch):
    code, requests, _ = run_main(monkeypatch, typed=["   "])

    assert code == 0
    assert requests == []


def test_interactive_answers_each_question_and_keeps_the_history(monkeypatch, capsys):
    code, requests, _ = run_main(monkeypatch, typed=["first?", "second?", ""])

    assert code == 0
    assert capsys.readouterr().out.count("the answer") == 2
    sent = [m["content"] for m in requests[1]["messages"]]
    assert sent == [chat.SYSTEM_PROMPT, "first?", "the answer", "second?"]


def test_interactive_keeps_going_after_an_ollama_error(monkeypatch, capsys):
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(500, json={"error": "crashed"})
        return httpx.Response(200, json=text_reply("second answer"))

    code, requests, _ = run_main(monkeypatch, typed=["first?", "second?", ""], handler=handler)

    out = capsys.readouterr().out
    assert code == 0
    assert "crashed" in out
    assert "second answer" in out
    # the failed question is not sent again with the next one
    assert [m["content"] for m in requests[1]["messages"]] == [chat.SYSTEM_PROMPT, "second?"]


def test_server_py_is_started_with_the_current_python(monkeypatch):
    _, _, factory = run_main(monkeypatch, argv=["hi"])

    config = factory.started_with[0]
    assert config.name == "github"
    assert config.command == chat.sys.executable
    assert config.args == [str(PROJECT_ROOT / "server.py")]
    assert config.cwd == str(PROJECT_ROOT)


def test_tools_from_the_server_are_sent_to_ollama(monkeypatch):
    _, requests, factory = run_main(monkeypatch, argv=["hi"])

    assert requests[0]["tools"] == chat.to_ollama_tools(factory.tools)


def test_one_shot_with_ollama_not_running_prints_the_message_and_returns_one(monkeypatch, capsys):
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    code, _, _ = run_main(monkeypatch, argv=["hi"], handler=handler)

    assert code == 1
    assert "Can't reach Ollama" in capsys.readouterr().out


def test_interactive_keeps_going_when_ollama_comes_back(monkeypatch, capsys):
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(200, json=text_reply("now it works"))

    code, _, _ = run_main(monkeypatch, typed=["first?", "second?", ""], handler=handler)

    out = capsys.readouterr().out
    assert code == 0
    assert "Can't reach Ollama" in out
    assert "now it works" in out


def test_utf8_output_lets_a_cp1252_console_print_any_character(monkeypatch):
    import io

    raw = io.BytesIO()
    console = io.TextIOWrapper(raw, encoding="cp1252", errors="strict")
    monkeypatch.setattr(chat.sys, "stdout", console)

    with pytest.raises(UnicodeEncodeError):
        print("\u2192 a \u201cquote\u201d", flush=True)

    chat.use_utf8_output()
    print("\u2192 a \u201cquote\u201d", flush=True)

    assert "\u2192".encode("utf-8") in raw.getvalue()


def test_a_server_that_cannot_start_prints_the_reason_and_returns_one(monkeypatch, capsys):
    code, requests, _ = run_main(monkeypatch, argv=["hi"], connect_error=McpConnectionError("Could not start the server (FileNotFoundError)."))

    assert code == 1
    assert "Could not start the server" in capsys.readouterr().out
    assert requests == []


def test_a_timeout_in_interactive_mode_is_printed_and_the_chat_goes_on(monkeypatch, capsys):
    mcp = FakeMCP(raises=McpTimeoutError("Calling get_repo_summary timed out."))
    handler_replies = iter([tool_call_reply(), tool_call_reply(), text_reply("second answer")])

    code, requests, _ = run_main(
        monkeypatch, typed=["first?", "second?", ""], mcp=mcp,
        handler=lambda request: httpx.Response(200, json=next(handler_replies)),
    )
    out = capsys.readouterr().out

    assert code == 0
    assert "timed out" in out


def test_a_lost_server_in_interactive_mode_ends_the_chat_with_one(monkeypatch, capsys):
    mcp = FakeMCP(raises=McpConnectionError("The server closed the connection."))

    code, _, _ = run_main(
        monkeypatch, typed=["first?", "never asked"], mcp=mcp,
        handler=lambda request: httpx.Response(200, json=tool_call_reply()),
    )

    assert code == 1
    assert "server closed the connection" in capsys.readouterr().out
