# tests for the command line in chat.py: it only reads questions and prints answers,
# the tool loop itself is tested in test_ai_engine.py
# a fake Ollama (httpx.MockTransport) and a fake MCP client are used, so nothing real is started

import asyncio
import io

import httpx
import pytest
from fake_ollama import FakeMCP, FakeOllama, make_tool, text_reply, tool_reply

import chat
from ai_engine import OllamaService
from mcp_client import McpConnectionError, McpTimeoutError
from mcp_client.servers import PROJECT_ROOT

REAL_ASYNC_CLIENT = httpx.AsyncClient
CALL = ("get_repo_summary", {"owner": "octo", "repo": "demo"})


class FakeClientFactory:
    # replaces McpClient, remembers how the server was configured
    def __init__(self, tools, connect_error=None, mcp=None):
        self.tools = tools
        self.connect_error = connect_error
        self.started_with = []
        self.mcp = mcp or FakeMCP(tools=tools)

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


def run_main(monkeypatch, argv=(), typed=(), replies=None, connect_error=None, mcp=None, env=None, capabilities=("tools",)):
    # argv: words after "chat.py"; typed: what the user types in interactive mode
    ollama = FakeOllama(replies or [text_reply("the answer")], capabilities=capabilities)
    replies_iter = iter(typed)
    created = []

    def fake_http(**kwargs):
        client = REAL_ASYNC_CLIENT(transport=httpx.MockTransport(ollama), **kwargs)
        created.append(client)
        return client

    factory = FakeClientFactory([make_tool("get_repo_summary"), make_tool("search_issues")], connect_error, mcp)
    monkeypatch.setattr(chat, "McpClient", factory)
    monkeypatch.setattr("ai_engine.ollama.httpx.AsyncClient", fake_http)
    monkeypatch.setattr(chat.sys, "argv", ["chat.py", *argv])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(replies_iter))
    for name, value in (env or {}).items():
        monkeypatch.setenv(name, value)

    code = asyncio.run(chat.main())
    return code, ollama, factory


def test_one_shot_prints_the_answer_and_a_summary_line_and_returns_zero(monkeypatch, capsys):
    code, ollama, _ = run_main(monkeypatch, argv=["how", "many", "stars?"])

    out = capsys.readouterr().out
    assert code == 0 and "the answer" in out
    assert "[done] model=llama3.2:3b rounds=1 tools=none" in out
    assert ollama.chats[0]["messages"][-1] == {"role": "user", "content": "how many stars?"}


def test_selected_and_executed_tools_are_shown(monkeypatch, capsys):
    run_main(monkeypatch, argv=["stars?"], replies=[tool_reply(CALL), text_reply("3 stars")])

    out = capsys.readouterr().out
    assert "[tool] get_repo_summary({'owner': 'octo', 'repo': 'demo'})" in out
    assert "tools=get_repo_summary" in out and "3 stars" in out


def test_a_tool_that_did_not_work_shows_its_status(monkeypatch, capsys):
    run_main(monkeypatch, argv=["x"], replies=[tool_reply(("multiply", {})), text_reply("no")])

    assert "[tool] multiply({}) -> unknown_tool" in capsys.readouterr().out


def test_one_shot_does_not_print_the_interactive_banner(monkeypatch, capsys):
    run_main(monkeypatch, argv=["hi"])

    assert "Loaded tools" not in capsys.readouterr().out


def test_a_missing_model_prints_the_fix_and_returns_one(monkeypatch, capsys):
    ollama = FakeOllama([text_reply("x")], show_status=404)
    monkeypatch.setattr("ai_engine.ollama.httpx.AsyncClient", lambda **kw: REAL_ASYNC_CLIENT(transport=httpx.MockTransport(ollama), **kw))
    monkeypatch.setattr(chat, "McpClient", FakeClientFactory([make_tool()]))
    monkeypatch.setattr(chat.sys, "argv", ["chat.py", "hi"])

    code = asyncio.run(chat.main())

    assert code == 1 and "ollama pull llama3.2:3b" in capsys.readouterr().out


def test_a_model_without_tool_support_prints_why_and_returns_one(monkeypatch, capsys):
    code, ollama, _ = run_main(monkeypatch, argv=["hi"], capabilities=("completion",))

    assert code == 1 and "cannot call tools" in capsys.readouterr().out and ollama.chats == []


def test_interactive_lists_the_tools_and_quits_on_an_empty_line(monkeypatch, capsys):
    code, ollama, _ = run_main(monkeypatch, typed=[""])

    out = capsys.readouterr().out
    assert code == 0 and "Loaded tools: get_repo_summary, search_issues" in out
    assert ollama.chats == []


def test_interactive_line_with_only_spaces_also_quits(monkeypatch):
    code, ollama, _ = run_main(monkeypatch, typed=["   "])

    assert code == 0 and ollama.chats == []


def test_interactive_answers_each_question_and_keeps_the_history(monkeypatch, capsys):
    code, ollama, _ = run_main(monkeypatch, typed=["first?", "second?", ""])

    assert code == 0 and capsys.readouterr().out.count("the answer") == 2
    assert [m["content"] for m in ollama.chats[1]["messages"]][1:] == ["first?", "the answer", "second?"]


def test_interactive_keeps_going_after_a_model_error(monkeypatch, capsys):
    replies = [lambda r: httpx.Response(400, json={"error": "crashed"}), text_reply("second answer")]

    code, ollama, _ = run_main(monkeypatch, typed=["first?", "second?", ""], replies=replies)

    out = capsys.readouterr().out
    assert code == 0 and "crashed" in out and "second answer" in out
    # the failed question is not sent again with the next one
    assert [m["content"] for m in ollama.chats[1]["messages"]][1:] == ["second?"]


def test_one_shot_with_ollama_not_running_prints_the_message_and_returns_one(monkeypatch, capsys):
    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    code, _, _ = run_main(monkeypatch, argv=["hi"], env={"OLLAMA_RETRIES": "0"}, replies=[refuse], capabilities=("tools",))
    # /api/show is answered by the fake, so the chat request is the one that fails
    assert code == 1 and "Can't reach Ollama" in capsys.readouterr().out


def test_server_py_is_started_with_the_current_python(monkeypatch):
    _, _, factory = run_main(monkeypatch, argv=["hi"])

    config = factory.started_with[0]
    assert (config.name, config.command) == ("github", chat.sys.executable)
    assert config.args == [str(PROJECT_ROOT / "server.py")] and config.cwd == str(PROJECT_ROOT)


def test_url_and_model_can_be_set_with_environment_variables(monkeypatch):
    seen = []
    ollama = FakeOllama([text_reply("ok")])

    def handler(request):
        seen.append(str(request.url))
        return ollama(request)

    monkeypatch.setattr("ai_engine.ollama.httpx.AsyncClient", lambda **kw: REAL_ASYNC_CLIENT(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(chat, "McpClient", FakeClientFactory([make_tool()]))
    monkeypatch.setattr(chat.sys, "argv", ["chat.py", "hi"])
    monkeypatch.setenv("OLLAMA_URL", "http://ollama:11434/api/chat")
    monkeypatch.setenv("OLLAMA_MODEL", "tiny:1b")

    assert asyncio.run(chat.main()) == 0

    assert seen == ["http://ollama:11434/api/show", "http://ollama:11434/api/chat"]
    assert ollama.chats[0]["model"] == "tiny:1b"


def test_a_bad_setting_prints_a_message_and_returns_one(monkeypatch, capsys):
    code, ollama, factory = run_main(monkeypatch, argv=["hi"], env={"AI_MAX_ROUNDS": "0"})

    assert code == 1 and "Invalid AI engine setting" in capsys.readouterr().out
    assert factory.started_with == []


def test_a_server_that_cannot_start_prints_the_reason_and_returns_one(monkeypatch, capsys):
    code, ollama, _ = run_main(monkeypatch, argv=["hi"], connect_error=McpConnectionError("Could not start the server (FileNotFoundError)."))

    assert code == 1 and "Could not start the server" in capsys.readouterr().out
    assert ollama.chats == []


def test_a_tool_timeout_does_not_end_the_chat(monkeypatch, capsys):
    mcp = FakeMCP(raises=McpTimeoutError("Calling get_repo_summary timed out."))
    replies = [tool_reply(CALL), text_reply("GitHub did not answer in time."), text_reply("second answer")]

    code, _, _ = run_main(monkeypatch, typed=["first?", "second?", ""], mcp=mcp, replies=replies)

    out = capsys.readouterr().out
    assert code == 0 and "-> timeout" in out and "second answer" in out


def test_a_lost_server_in_interactive_mode_ends_the_chat_with_one(monkeypatch, capsys):
    mcp = FakeMCP(raises=McpConnectionError("The server closed the connection."))

    code, _, _ = run_main(monkeypatch, typed=["first?", "never asked"], mcp=mcp, replies=[tool_reply(CALL)])

    assert code == 1 and "server closed the connection" in capsys.readouterr().out


def test_utf8_output_lets_a_cp1252_console_print_any_character(monkeypatch):
    raw = io.BytesIO()
    console = io.TextIOWrapper(raw, encoding="cp1252", errors="strict")
    monkeypatch.setattr(chat.sys, "stdout", console)

    with pytest.raises(UnicodeEncodeError):
        print("\u2192 a \u201cquote\u201d", flush=True)

    chat.use_utf8_output()
    print("\u2192 a \u201cquote\u201d", flush=True)

    assert "\u2192".encode("utf-8") in raw.getvalue()


def test_the_cli_uses_the_ollama_service_of_the_engine():
    assert chat.OllamaService is OllamaService
