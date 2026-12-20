# tests of the orchestration package: tool descriptions, argument clean-up, the tool loop and Ollama errors
# a fake Ollama (httpx.MockTransport) and a fake MCP client are used, so nothing real is started

import asyncio
import json

import httpx
import pytest

import orchestration
from fake_ollama import REPO_SCHEMA, FakeMCP, make_tool, ollama_tools, text_reply, tool_call_reply, tool_reply
from mcp_client import McpInvalidArgumentsError, McpTimeoutError, McpToolNotFoundError


def test_tool_is_wrapped_in_the_format_ollama_wants():
    result = orchestration.to_ollama_tools([make_tool("get_repo_summary", "Gets a repo.")])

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
    result = orchestration.to_ollama_tools([make_tool(description=None)])

    assert result[0]["function"]["description"] == ""


def test_no_tools_gives_empty_list():
    assert orchestration.to_ollama_tools([]) == []


def test_tool_order_is_kept():
    result = orchestration.to_ollama_tools([make_tool("a"), make_tool("b"), make_tool("c")])

    assert [t["function"]["name"] for t in result] == ["a", "b", "c"]


def test_known_arguments_are_kept():
    args = {"owner": "octo", "repo": "demo", "limit": 3}

    assert orchestration.clean_args(args, REPO_SCHEMA) == args


def test_made_up_arguments_are_dropped():
    args = {"owner": "octo", "repo": "demo", "stars": 5, "language": "Python"}

    assert orchestration.clean_args(args, REPO_SCHEMA) == {"owner": "octo", "repo": "demo"}


def test_none_values_are_dropped():
    args = {"owner": "octo", "repo": "demo", "limit": None}

    assert orchestration.clean_args(args, REPO_SCHEMA) == {"owner": "octo", "repo": "demo"}


def test_false_zero_and_empty_text_are_kept():
    # these mean something, only None counts as "not given"
    schema = {"properties": {"flag": {}, "count": {}, "text": {}}}
    args = {"flag": False, "count": 0, "text": ""}

    assert orchestration.clean_args(args, schema) == args


def test_schema_without_properties_drops_everything():
    assert orchestration.clean_args({"a": 1}, {}) == {}


def test_no_arguments_stay_empty():
    assert orchestration.clean_args({}, REPO_SCHEMA) == {}


def test_original_arguments_are_not_changed():
    args = {"owner": "octo", "junk": 1}
    orchestration.clean_args(args, REPO_SCHEMA)

    assert args == {"owner": "octo", "junk": 1}


def run_answer(replies, question="hi?", mcp=None, tools=None, history=None):
    # replies: what the fake Ollama says, one item per request (the last one repeats)
    mcp = mcp or FakeMCP()
    tools = tools if tools is not None else ollama_tools("get_repo_summary")
    history = history if history is not None else [{"role": "system", "content": orchestration.SYSTEM_PROMPT}]
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        index = min(len(requests) - 1, len(replies) - 1)
        return httpx.Response(200, json=replies[index])

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await orchestration.answer(question, http, mcp, tools, history)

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
    assert body["model"] == orchestration.MODEL
    assert body["stream"] is False
    assert body["tools"] == tools
    assert body["messages"][0] == {"role": "system", "content": orchestration.SYSTEM_PROMPT}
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

    assert requests[1]["messages"][-1]["content"] == orchestration.EMPTY_RESULT_TEXT
    assert "no results" in orchestration.EMPTY_RESULT_TEXT.lower()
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

    assert len(requests) == orchestration.MAX_ROUNDS
    assert len(mcp.calls) == orchestration.MAX_ROUNDS
    assert "too many tools" in result


def test_reply_with_no_content_gives_empty_text():
    result, _, _, _ = run_answer([{"message": {"role": "assistant"}}])

    assert result == ""


def test_history_carries_over_to_the_next_question():
    history = [{"role": "system", "content": orchestration.SYSTEM_PROMPT}]
    run_answer([text_reply("first answer")], question="first?", history=history)

    _, requests, _, _ = run_answer([text_reply("second answer")], question="second?", history=history)

    sent = [m["content"] for m in requests[0]["messages"]]
    assert sent == [orchestration.SYSTEM_PROMPT, "first?", "first answer", "second?"]


def test_system_prompt_sends_plain_newest_questions_to_list_issues():
    # list_issues is already newest first, search_issues needs search words,
    # without this rule the small model called search_issues with an empty text
    assert "call list_issues" in orchestration.SYSTEM_PROMPT
    assert "newest first" in orchestration.SYSTEM_PROMPT


def test_system_prompt_keeps_search_issues_for_questions_with_words():
    # this wording is what makes the small model use sort=newest on searches
    assert "search_issues only when the user gives words to search for" in orchestration.SYSTEM_PROMPT
    assert "set sort to newest" in orchestration.SYSTEM_PROMPT


def test_system_prompt_no_longer_sends_every_newest_question_to_search_issues():
    assert "asks for the newest or latest issues, call search_issues" not in orchestration.SYSTEM_PROMPT


def run_failing_ollama(handler, history=None):
    history = history if history is not None else [{"role": "system", "content": orchestration.SYSTEM_PROMPT}]

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await orchestration.answer("hi?", http, FakeMCP(), ollama_tools("get_repo_summary"), history)

    return go, history


def test_missing_model_gives_a_clear_message_with_the_fix():
    go, _ = run_failing_ollama(
        lambda request: httpx.Response(404, json={"error": "model 'llama3.2:3b' not found"})
    )

    with pytest.raises(orchestration.OllamaError) as problem:
        asyncio.run(go())

    message = str(problem.value)
    assert "model 'llama3.2:3b' not found" in message
    assert f"ollama pull {orchestration.MODEL}" in message


def test_other_errors_show_what_ollama_said():
    go, _ = run_failing_ollama(
        lambda request: httpx.Response(400, json={"error": "this model does not support tools"})
    )

    with pytest.raises(orchestration.OllamaError) as problem:
        asyncio.run(go())

    assert "this model does not support tools" in str(problem.value)
    assert "ollama pull" not in str(problem.value)


def test_error_without_a_json_body_still_mentions_the_status():
    go, _ = run_failing_ollama(lambda request: httpx.Response(500, text="boom"))

    with pytest.raises(orchestration.OllamaError) as problem:
        asyncio.run(go())

    assert "500" in str(problem.value)


def test_slow_ollama_gives_a_timeout_message():
    def handler(request):
        raise httpx.ReadTimeout("too slow", request=request)

    go, _ = run_failing_ollama(handler)

    with pytest.raises(orchestration.OllamaError) as problem:
        asyncio.run(go())

    assert "too long" in str(problem.value)


def test_failed_question_is_not_left_in_the_history():
    go, history = run_failing_ollama(lambda request: httpx.Response(404, json={"error": "nope"}))

    with pytest.raises(orchestration.OllamaError):
        asyncio.run(go())

    assert history == [{"role": "system", "content": orchestration.SYSTEM_PROMPT}]


def test_error_in_a_later_round_removes_the_whole_exchange_from_history():
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(200, json=tool_reply(("get_repo_summary", {"owner": "o", "repo": "r"})))
        return httpx.Response(500, json={"error": "crashed"})

    go, history = run_failing_ollama(handler)

    with pytest.raises(orchestration.OllamaError):
        asyncio.run(go())

    assert len(calls) == 2
    assert history == [{"role": "system", "content": orchestration.SYSTEM_PROMPT}]


def test_ollama_not_running_gives_a_clear_message():
    def handler(request):
        raise httpx.ConnectError("All connection attempts failed", request=request)

    go, _ = run_failing_ollama(handler)

    with pytest.raises(orchestration.OllamaError) as problem:
        asyncio.run(go())

    assert "Can't reach Ollama at localhost:11434. Is it running?" in str(problem.value)


def test_failed_connection_removes_the_question_from_the_history():
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    go, history = run_failing_ollama(handler)

    with pytest.raises(orchestration.OllamaError):
        asyncio.run(go())

    assert history == [{"role": "system", "content": orchestration.SYSTEM_PROMPT}]


def test_ollama_url_and_model_can_be_set_with_environment_variables():
    from orchestration.ollama import settings_from_environment

    assert settings_from_environment({"OLLAMA_URL": "http://ollama:11434/api/chat", "OLLAMA_MODEL": "tiny:1b"}) == (
        "http://ollama:11434/api/chat",
        "tiny:1b",
    )


def test_ollama_url_and_model_have_defaults():
    from orchestration.ollama import settings_from_environment

    assert settings_from_environment({}) == ("http://localhost:11434/api/chat", "llama3.2:3b")



def tool_loop(mcp, replies):
    # runs answer() with a model that first calls a tool and then answers
    async def scenario():
        sent = []

        def handler(request):
            sent.append(json.loads(request.content))
            return httpx.Response(200, json=next(replies))

        http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        history = [{"role": "system", "content": orchestration.SYSTEM_PROMPT}]
        async with http:
            return await orchestration.answer("q", http, mcp, ollama_tools("get_repo_summary"), history), history

    return asyncio.run(scenario())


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


def test_the_unreachable_message_names_the_configured_address(monkeypatch):
    from orchestration import ollama

    monkeypatch.setattr(ollama, "OLLAMA_URL", "http://ollama:11434/api/chat")

    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    go, _ = run_failing_ollama(handler)

    with pytest.raises(orchestration.OllamaError) as problem:
        asyncio.run(go())

    assert "Can't reach Ollama at ollama:11434. Is it running?" in str(problem.value)


def test_a_turn_reports_the_tools_the_model_called():
    replies = [tool_reply(("get_repo_summary", {"owner": "o", "repo": "r", "stars": None})), text_reply("done")]
    seen = []

    async def go():
        sent = iter(replies)
        http = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=next(sent))))
        history = [{"role": "system", "content": orchestration.SYSTEM_PROMPT}]
        async with http:
            return await orchestration.run_turn(
                "q", http, FakeMCP(), ollama_tools("get_repo_summary"), history,
                on_tool_call=lambda name, args: seen.append((name, args)),
            )

    turn = asyncio.run(go())

    assert turn.answer == "done"
    assert turn.tool_calls == [
        orchestration.ToolCallRecord(name="get_repo_summary", arguments={"owner": "o", "repo": "r"}, is_error=False)
    ]
    assert seen == [("get_repo_summary", {"owner": "o", "repo": "r"})]


def test_a_failed_tool_and_a_mistake_of_the_model_are_marked_in_the_record():
    mistake = McpToolNotFoundError("No tool named 'nope'.")
    failed = FakeMCP(texts=["not found"], is_error=True)

    for mcp, expected_text in ((FakeMCP(raises=mistake), str(mistake)), (failed, "not found")):
        replies = iter([tool_reply(("get_repo_summary", {})), text_reply("ok")])

        async def go():
            http = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=next(replies))))
            history = [{"role": "system", "content": orchestration.SYSTEM_PROMPT}]
            async with http:
                turn = await orchestration.run_turn("q", http, mcp, ollama_tools("get_repo_summary"), history)
            return turn, history

        turn, history = asyncio.run(go())

        assert turn.tool_calls[0].is_error is True
        assert [m for m in history if m["role"] == "tool"][0]["content"] == expected_text


def test_giving_up_after_too_many_rounds_still_lists_the_calls():
    async def go():
        http = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=tool_reply(("get_repo_summary", {})))))
        history = [{"role": "system", "content": orchestration.SYSTEM_PROMPT}]
        async with http:
            return await orchestration.run_turn("q", http, FakeMCP(), ollama_tools("get_repo_summary"), history)

    turn = asyncio.run(go())

    assert turn.answer == orchestration.GAVE_UP_TEXT
    assert len(turn.tool_calls) == orchestration.MAX_ROUNDS
