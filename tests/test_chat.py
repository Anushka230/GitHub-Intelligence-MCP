# tests for the helper functions and the tool loop in chat.py
# a fake Ollama (httpx.MockTransport) and a fake MCP client are used, so nothing
# real is started

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

import chat
from mcp_client import McpConnectionError, McpInvalidArgumentsError, McpTimeoutError, McpToolNotFoundError
from mcp_client.servers import PROJECT_ROOT

REPO_SCHEMA = {
    "type": "object",
    "properties": {"owner": {"type": "string"}, "repo": {"type": "string"}, "limit": {"type": "integer"}},
    "required": ["owner", "repo"],
}


def make_tool(name="get_repo_summary", description="Gets a repo.", schema=REPO_SCHEMA):
    return SimpleNamespace(name=name, description=description, input_schema=schema)


def ollama_tools(*names):
    return chat.to_ollama_tools([make_tool(n) for n in names])


# ---- to_ollama_tools ----

def test_tool_is_wrapped_in_the_format_ollama_wants():
    result = chat.to_ollama_tools([make_tool("get_repo_summary", "Gets a repo.")])

    assert result == [
        {
            "type": "function",
            "function": {
                "name": "get_repo_summary",
                "description": "Gets a repo.",
                "parameters": REPO_SCHEMA,
            },
        }
    ]


def test_missing_description_becomes_empty_text():
    result = chat.to_ollama_tools([make_tool(description=None)])

    assert result[0]["function"]["description"] == ""


def test_no_tools_gives_empty_list():
    assert chat.to_ollama_tools([]) == []


def test_tool_order_is_kept():
    result = chat.to_ollama_tools([make_tool("a"), make_tool("b"), make_tool("c")])

    assert [t["function"]["name"] for t in result] == ["a", "b", "c"]


# ---- clean_args ----

def test_known_arguments_are_kept():
    args = {"owner": "octo", "repo": "demo", "limit": 3}

    assert chat.clean_args(args, REPO_SCHEMA) == args


def test_made_up_arguments_are_dropped():
    args = {"owner": "octo", "repo": "demo", "stars": 5, "language": "Python"}

    assert chat.clean_args(args, REPO_SCHEMA) == {"owner": "octo", "repo": "demo"}


def test_none_values_are_dropped():
    args = {"owner": "octo", "repo": "demo", "limit": None}

    assert chat.clean_args(args, REPO_SCHEMA) == {"owner": "octo", "repo": "demo"}


def test_false_zero_and_empty_text_are_kept():
    # these mean something, only None counts as "not given"
    schema = {"properties": {"flag": {}, "count": {}, "text": {}}}
    args = {"flag": False, "count": 0, "text": ""}

    assert chat.clean_args(args, schema) == args


def test_schema_without_properties_drops_everything():
    assert chat.clean_args({"a": 1}, {}) == {}


def test_no_arguments_stay_empty():
    assert chat.clean_args({}, REPO_SCHEMA) == {}


def test_original_arguments_are_not_changed():
    args = {"owner": "octo", "junk": 1}
    chat.clean_args(args, REPO_SCHEMA)

    assert args == {"owner": "octo", "junk": 1}


# ---- the tool loop (answer) ----

class FakeMCP:
    # stands in for the MCP client, remembers every call it gets
    def __init__(self, texts=None, is_error=False, raises=None):
        self.texts = ["tool result"] if texts is None else texts
        self.is_error = is_error
        self.raises = raises
        self.calls = []

    async def call_tool(self, name, args):
        self.calls.append((name, args))
        if self.raises is not None:
            raise self.raises
        return SimpleNamespace(text="\n".join(self.texts), is_error=self.is_error)


def text_reply(text):
    return {"message": {"role": "assistant", "content": text}}


def tool_reply(*calls):
    return {
        "message": {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"function": {"name": n, "arguments": a}} for n, a in calls],
        }
    }


def run_answer(replies, question="hi?", mcp=None, tools=None, history=None):
    # replies: what the fake Ollama says, one item per request (the last one repeats)
    mcp = mcp or FakeMCP()
    tools = tools if tools is not None else ollama_tools("get_repo_summary")
    history = history if history is not None else [{"role": "system", "content": chat.SYSTEM_PROMPT}]
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        index = min(len(requests) - 1, len(replies) - 1)
        return httpx.Response(200, json=replies[index])

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await chat.answer(question, http, mcp, tools, history)

    return asyncio.run(go()), requests, mcp, history


def test_plain_answer_is_returned_without_calling_tools():
    result, requests, mcp, _ = run_answer([text_reply("Hello there")])

    assert result == "Hello there"
    assert len(requests) == 1
    assert mcp.calls == []


def test_question_and_answer_are_added_to_history():
    _, _, _, history = run_answer([text_reply("Hello there")], question="hi?")

    assert [m["role"] for m in history] == ["system", "user", "assistant"]
    assert history[1]["content"] == "hi?"
    assert history[2]["content"] == "Hello there"


def test_request_has_model_tools_and_no_streaming():
    tools = ollama_tools("get_repo_summary")
    _, requests, _, _ = run_answer([text_reply("ok")], tools=tools)

    body = requests[0]
    assert body["model"] == chat.MODEL
    assert body["stream"] is False
    assert body["tools"] == tools
    assert body["messages"][0] == {"role": "system", "content": chat.SYSTEM_PROMPT}
    assert body["messages"][-1] == {"role": "user", "content": "hi?"}


def test_tool_call_is_run_and_its_result_goes_back_to_the_model():
    replies = [
        tool_reply(("get_repo_summary", {"owner": "octo", "repo": "demo"})),
        text_reply("It has 3 stars."),
    ]
    mcp = FakeMCP(texts=["stars: 3"])

    result, requests, mcp, history = run_answer(replies, mcp=mcp)

    assert result == "It has 3 stars."
    assert mcp.calls == [("get_repo_summary", {"owner": "octo", "repo": "demo"})]
    assert len(requests) == 2
    tool_message = requests[1]["messages"][-1]
    assert tool_message == {"role": "tool", "tool_name": "get_repo_summary", "content": "stars: 3"}
    assert history[-1]["content"] == "It has 3 stars."


def test_made_up_arguments_never_reach_the_server():
    replies = [
        tool_reply(("get_repo_summary", {"owner": "octo", "repo": "demo", "stars": None, "language": "x"})),
        text_reply("done"),
    ]

    _, _, mcp, _ = run_answer(replies)

    assert mcp.calls == [("get_repo_summary", {"owner": "octo", "repo": "demo"})]


def test_several_tool_calls_in_one_message_are_all_run_in_order():
    replies = [
        tool_reply(
            ("get_repo_summary", {"owner": "a", "repo": "one"}),
            ("get_repo_summary", {"owner": "b", "repo": "two"}),
        ),
        text_reply("both done"),
    ]

    result, requests, mcp, _ = run_answer(replies)

    assert [args["repo"] for _, args in mcp.calls] == ["one", "two"]
    assert [m["role"] for m in requests[1]["messages"][-2:]] == ["tool", "tool"]
    assert result == "both done"


def test_text_blocks_of_a_result_are_joined_with_new_lines():
    replies = [tool_reply(("get_repo_summary", {"owner": "o", "repo": "r"})), text_reply("ok")]
    mcp = FakeMCP(texts=["first", "second", "third"])

    _, requests, _, _ = run_answer(replies, mcp=mcp)

    assert requests[1]["messages"][-1]["content"] == "first\nsecond\nthird"


def test_empty_tool_result_is_sent_as_an_explicit_message():
    # an empty result gave the small model room to invent items, so it must be told clearly
    replies = [tool_reply(("get_repo_summary", {"owner": "o", "repo": "r"})), text_reply("none found")]
    mcp = FakeMCP(texts=[])

    result, requests, _, _ = run_answer(replies, mcp=mcp)

    assert requests[1]["messages"][-1]["content"] == chat.EMPTY_RESULT_TEXT
    assert "no results" in chat.EMPTY_RESULT_TEXT.lower()
    assert result == "none found"


def test_a_result_with_text_is_not_replaced_by_the_empty_message():
    replies = [tool_reply(("get_repo_summary", {"owner": "o", "repo": "r"})), text_reply("ok")]

    _, requests, _, _ = run_answer(replies, mcp=FakeMCP(texts=["real text"]))

    assert requests[1]["messages"][-1]["content"] == "real text"


def test_unknown_tool_does_not_crash_and_its_error_goes_back():
    replies = [tool_reply(("multiply", {"a": 1, "b": 2})), text_reply("I can't do that")]
    mcp = FakeMCP(texts=["Unknown tool: multiply"], is_error=True)

    result, requests, mcp, _ = run_answer(replies, mcp=mcp)

    assert mcp.calls == [("multiply", {})]  # no schema known, so no arguments are passed on
    assert requests[1]["messages"][-1]["content"] == "Unknown tool: multiply"
    assert result == "I can't do that"


def test_stops_after_max_rounds_when_the_model_keeps_calling_tools():
    replies = [tool_reply(("get_repo_summary", {"owner": "o", "repo": "r"}))]  # repeats forever

    result, requests, mcp, _ = run_answer(replies)

    assert len(requests) == chat.MAX_ROUNDS
    assert len(mcp.calls) == chat.MAX_ROUNDS
    assert "too many tools" in result


def test_reply_with_no_content_gives_empty_text():
    result, _, _, _ = run_answer([{"message": {"role": "assistant"}}])

    assert result == ""


def test_history_carries_over_to_the_next_question():
    history = [{"role": "system", "content": chat.SYSTEM_PROMPT}]
    run_answer([text_reply("first answer")], question="first?", history=history)

    _, requests, _, _ = run_answer([text_reply("second answer")], question="second?", history=history)

    sent = [m["content"] for m in requests[0]["messages"]]
    assert sent == [chat.SYSTEM_PROMPT, "first?", "first answer", "second?"]


def test_system_prompt_sends_plain_newest_questions_to_list_issues():
    # list_issues is already newest first, search_issues needs search words,
    # without this rule the small model called search_issues with an empty text
    assert "call list_issues" in chat.SYSTEM_PROMPT
    assert "newest first" in chat.SYSTEM_PROMPT


def test_system_prompt_keeps_search_issues_for_questions_with_words():
    # this wording is what makes the small model use sort=newest on searches
    assert "search_issues only when the user gives words to search for" in chat.SYSTEM_PROMPT
    assert "set sort to newest" in chat.SYSTEM_PROMPT


def test_system_prompt_no_longer_sends_every_newest_question_to_search_issues():
    assert "asks for the newest or latest issues, call search_issues" not in chat.SYSTEM_PROMPT


# ---- Ollama errors ----

def run_failing_ollama(handler, history=None):
    history = history if history is not None else [{"role": "system", "content": chat.SYSTEM_PROMPT}]

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await chat.answer("hi?", http, FakeMCP(), ollama_tools("get_repo_summary"), history)

    return go, history


def test_missing_model_gives_a_clear_message_with_the_fix():
    go, _ = run_failing_ollama(
        lambda request: httpx.Response(404, json={"error": "model 'llama3.2:3b' not found"})
    )

    with pytest.raises(chat.OllamaError) as problem:
        asyncio.run(go())

    message = str(problem.value)
    assert "model 'llama3.2:3b' not found" in message
    assert f"ollama pull {chat.MODEL}" in message


def test_other_errors_show_what_ollama_said():
    go, _ = run_failing_ollama(
        lambda request: httpx.Response(400, json={"error": "this model does not support tools"})
    )

    with pytest.raises(chat.OllamaError) as problem:
        asyncio.run(go())

    assert "this model does not support tools" in str(problem.value)
    assert "ollama pull" not in str(problem.value)


def test_error_without_a_json_body_still_mentions_the_status():
    go, _ = run_failing_ollama(lambda request: httpx.Response(500, text="boom"))

    with pytest.raises(chat.OllamaError) as problem:
        asyncio.run(go())

    assert "500" in str(problem.value)


def test_slow_ollama_gives_a_timeout_message():
    def handler(request):
        raise httpx.ReadTimeout("too slow", request=request)

    go, _ = run_failing_ollama(handler)

    with pytest.raises(chat.OllamaError) as problem:
        asyncio.run(go())

    assert "too long" in str(problem.value)


def test_failed_question_is_not_left_in_the_history():
    go, history = run_failing_ollama(lambda request: httpx.Response(404, json={"error": "nope"}))

    with pytest.raises(chat.OllamaError):
        asyncio.run(go())

    assert history == [{"role": "system", "content": chat.SYSTEM_PROMPT}]


def test_error_in_a_later_round_removes_the_whole_exchange_from_history():
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(200, json=tool_reply(("get_repo_summary", {"owner": "o", "repo": "r"})))
        return httpx.Response(500, json={"error": "crashed"})

    go, history = run_failing_ollama(handler)

    with pytest.raises(chat.OllamaError):
        asyncio.run(go())

    assert len(calls) == 2
    assert history == [{"role": "system", "content": chat.SYSTEM_PROMPT}]


# ---- main() ----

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


# ---- Ollama not running ----

def test_ollama_not_running_gives_a_clear_message():
    def handler(request):
        raise httpx.ConnectError("All connection attempts failed", request=request)

    go, _ = run_failing_ollama(handler)

    with pytest.raises(chat.OllamaError) as problem:
        asyncio.run(go())

    assert "Can't reach Ollama at localhost:11434. Is it running?" in str(problem.value)


def test_failed_connection_removes_the_question_from_the_history():
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    go, history = run_failing_ollama(handler)

    with pytest.raises(chat.OllamaError):
        asyncio.run(go())

    assert history == [{"role": "system", "content": chat.SYSTEM_PROMPT}]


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


def test_ollama_url_and_model_can_be_set_with_environment_variables(monkeypatch):
    import importlib

    monkeypatch.setenv("OLLAMA_URL", "http://ollama:11434/api/chat")
    monkeypatch.setenv("OLLAMA_MODEL", "tiny:1b")
    try:
        importlib.reload(chat)
        assert chat.OLLAMA_URL == "http://ollama:11434/api/chat"
        assert chat.MODEL == "tiny:1b"
    finally:
        monkeypatch.undo()
        importlib.reload(chat)

    assert chat.OLLAMA_URL == "http://localhost:11434/api/chat"
    assert chat.MODEL == "llama3.2:3b"


# ---- errors of the MCP client ----

def tool_loop(mcp, replies):
    # runs answer() with a model that first calls a tool and then answers
    async def scenario():
        sent = []

        def handler(request):
            sent.append(json.loads(request.content))
            return httpx.Response(200, json=next(replies))

        http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        history = [{"role": "system", "content": chat.SYSTEM_PROMPT}]
        async with http:
            return await chat.answer("q", http, mcp, ollama_tools("get_repo_summary"), history), history

    return asyncio.run(scenario())


def tool_call_reply(name="get_repo_summary", args=None):
    call = {"function": {"name": name, "arguments": args or {}}}
    return {"message": {"role": "assistant", "content": "", "tool_calls": [call]}}


@pytest.mark.parametrize("mistake", [
    McpInvalidArgumentsError("get_repo_summary", ["repo: 'x' is not of type 'integer'"]),
    McpToolNotFoundError("No tool named 'nope'."),
])
def test_a_mistake_of_the_model_goes_back_to_it_as_the_tool_message(mistake):
    mcp = FakeMCP(raises=mistake)

    answer_text, history = tool_loop(mcp, iter([tool_call_reply(), text_reply("fixed it")]))

    assert answer_text == "fixed it"
    tool_message = [m for m in history if m["role"] == "tool"][0]
    assert tool_message["content"] == str(mistake)


def test_a_timeout_of_a_tool_call_is_not_hidden_from_the_user():
    mcp = FakeMCP(raises=McpTimeoutError("Calling x timed out."))

    with pytest.raises(McpTimeoutError):
        tool_loop(mcp, iter([tool_call_reply()]))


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
