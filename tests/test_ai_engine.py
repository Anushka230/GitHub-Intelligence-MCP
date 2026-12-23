# tests for the AI engine: Ollama service, tool loop, limits, errors, configuration
# a fake Ollama and a fake MCP client are used, nothing real is started

import asyncio
import json

import httpx
import pytest
from fake_ollama import FakeMCP, FakeOllama, make_service, make_tool, text_reply, tool_reply

from ai_engine import (
    EMPTY_RESULT_TEXT,
    AiConfig,
    AiEngine,
    AiEngineError,
    ModelToolSupportError,
    OllamaConnectionError,
    OllamaModelNotFoundError,
    OllamaResponseError,
    OllamaTimeoutError,
    clean_args,
    to_ollama_tools,
)
from ai_engine.ollama import parse_message
from ai_engine.tools import is_write_tool, shorten
from mcp_client import McpConnectionError, McpInvalidArgumentsError, McpProtocolError, McpTimeoutError, McpToolNotFoundError

OWNER_REPO = {"owner": "octo", "repo": "demo"}


def with_limit(n):
    return {**OWNER_REPO, "limit": n}


def server_error(request):
    return httpx.Response(500, json={"error": "crashed"})


def bad_request(request):
    return httpx.Response(400, json={"error": "bad request"})


def run_engine(replies, questions=("hi?",), mcp=None, config=None, **engine_args):
    """Ask the questions one after the other. Returns (results, fake ollama, fake mcp, engine)."""
    ollama = FakeOllama(replies)
    mcp = mcp or FakeMCP()
    llm, http = make_service(ollama, **(config or {}))

    async def go():
        async with http:
            engine = AiEngine(mcp, llm, **engine_args)
            return engine, [await engine.ask(q) for q in questions]

    engine, results = asyncio.run(go())
    return results, ollama, mcp, engine


def run_failing(replies, mcp=None, config=None, **engine_args):
    """Returns (go, engine, fake ollama), go() asks one question and is expected to raise."""
    ollama = FakeOllama(replies)
    mcp = mcp or FakeMCP()
    llm, http = make_service(ollama, **(config or {}))
    engine = AiEngine(mcp, llm, **engine_args)

    async def go():
        async with http:
            await engine.ask("hi?")

    return go, engine, ollama


# ---- tool format ----

def test_tool_is_wrapped_in_the_format_ollama_wants():
    tool = make_tool("get_repo_summary", "Gets a repo.")

    assert to_ollama_tools([tool]) == [
        {"type": "function", "function": {"name": "get_repo_summary", "description": "Gets a repo.", "parameters": tool.input_schema}}
    ]


def test_missing_description_becomes_empty_text_and_order_is_kept():
    result = to_ollama_tools([make_tool("b", description=""), make_tool("a")])

    assert [t["function"]["name"] for t in result] == ["b", "a"]
    assert result[0]["function"]["description"] == ""
    assert to_ollama_tools([]) == []


def test_made_up_and_none_arguments_are_dropped_but_false_zero_and_empty_text_stay():
    schema = {"properties": {"flag": {}, "count": {}, "text": {}, "x": {}}}

    assert clean_args({"flag": False, "count": 0, "text": "", "x": None, "junk": 1}, schema) == {"flag": False, "count": 0, "text": ""}
    assert clean_args({"a": 1}, {}) == {}


def test_long_tool_text_is_cut_with_a_note():
    assert shorten("abc", 10) == "abc"
    cut = shorten("a" * 50, 10)
    assert cut.startswith("a" * 10) and "40 more characters" in cut


@pytest.mark.parametrize("name", ["create_issue", "delete_branch", "merge_pull_request", "Update_file", "add_comment"])
def test_write_tools_are_recognised(name):
    assert is_write_tool(name)


@pytest.mark.parametrize("name", ["get_issues_by_label", "list_issues", "search_code", "hello", "get_old_issues"])
def test_read_tools_are_not_flagged(name):
    assert not is_write_tool(name)


# ---- configuration ----

def test_defaults_match_the_documented_values():
    config = AiConfig()

    assert config.ollama_url == "http://localhost:11434"
    assert config.model == "llama3.2:3b"
    assert (config.timeout, config.retries, config.max_rounds, config.max_tool_calls) == (300, 2, 5, 10)


@pytest.mark.parametrize("given", ["http://ollama:11434/api/chat", "http://ollama:11434/", "http://ollama:11434", "http://ollama:11434/api/chat/"])
def test_the_old_full_chat_address_and_the_base_address_both_work(given):
    assert AiConfig(ollama_url=given).ollama_url == "http://ollama:11434"


def test_settings_come_from_environment_variables_and_empty_ones_are_ignored():
    config = AiConfig.from_env({
        "OLLAMA_URL": "http://box:1234", "OLLAMA_MODEL": "tiny:1b", "OLLAMA_TIMEOUT": "12.5", "OLLAMA_RETRIES": "0",
        "OLLAMA_NUM_CTX": "4096", "AI_MAX_ROUNDS": "3", "AI_MAX_TOOL_CALLS": "4", "AI_MAX_HISTORY": "10",
        "OLLAMA_KEEP_ALIVE": "10m", "OLLAMA_TEMPERATURE": "0.3", "AI_MAX_TOOL_CHARS": "500",
    })

    assert (config.ollama_url, config.model, config.timeout, config.retries) == ("http://box:1234", "tiny:1b", 12.5, 0)
    assert (config.num_ctx, config.max_rounds, config.max_tool_calls, config.max_history_messages) == (4096, 3, 4, 10)
    assert (config.keep_alive, config.temperature, config.max_tool_chars) == ("10m", 0.3, 500)
    assert AiConfig.from_env({"OLLAMA_MODEL": "  "}).model == "llama3.2:3b"


@pytest.mark.parametrize("env", [{"OLLAMA_TIMEOUT": "soon"}, {"AI_MAX_ROUNDS": "0"}, {"OLLAMA_URL": "localhost"}, {"OLLAMA_RETRIES": "-1"}])
def test_a_bad_setting_is_refused_with_a_readable_message(env):
    with pytest.raises(ValueError, match="Invalid AI engine setting"):
        AiConfig.from_env(env)


# ---- reading the reply of the model ----

def test_reply_is_parsed_with_token_counts():
    message = parse_message(tool_reply(("a", {"x": 1}), prompt_eval_count=7, eval_count=3))

    assert message.tool_calls[0].name == "a" and message.tool_calls[0].arguments == {"x": 1}
    assert (message.prompt_tokens, message.completion_tokens) == (7, 3)


def test_arguments_sent_as_json_text_are_read():
    body = {"message": {"content": "", "tool_calls": [{"function": {"name": "a", "arguments": '{"x": 1}'}}]}}

    assert parse_message(body).tool_calls[0].arguments == {"x": 1}


@pytest.mark.parametrize("function", [
    {"name": "a", "arguments": "{not json"},
    {"name": "a", "arguments": [1, 2]},
    {"arguments": {}},
    {"name": "   "},
    "text",
])
def test_unreadable_tool_calls_are_kept_with_a_problem(function):
    call = parse_message({"message": {"tool_calls": [{"function": function}]}}).tool_calls[0]

    assert call.problem


def test_missing_arguments_mean_no_arguments_and_null_content_means_empty_text():
    message = parse_message({"message": {"content": None, "tool_calls": [{"function": {"name": "a"}}]}})

    assert message.content == "" and message.tool_calls[0].arguments == {} and message.tool_calls[0].problem is None


@pytest.mark.parametrize("body", [[], {}, {"message": "hi"}, {"message": {"content": 5}}, {"message": {"tool_calls": "x"}}])
def test_a_reply_that_is_not_a_chat_message_is_an_error(body):
    with pytest.raises(OllamaResponseError):
        parse_message(body)


# ---- simple questions ----

def test_plain_answer_is_returned_without_calling_tools():
    results, ollama, mcp, _ = run_engine([text_reply("Hello there")])

    assert results[0].answer == "Hello there"
    assert results[0].stopped_reason == "answered" and results[0].tool_executions == []
    assert mcp.calls == [] and len(ollama.chats) == 1


def test_request_has_model_tools_options_and_no_streaming():
    _, ollama, _, _ = run_engine([text_reply("ok")], config={"num_ctx": 2048, "keep_alive": "5m", "model": "tiny:1b"})

    body = ollama.chats[0]
    assert body["model"] == "tiny:1b" and body["stream"] is False
    assert body["options"] == {"temperature": 0.0, "num_ctx": 2048} and body["keep_alive"] == "5m"
    assert body["tools"] == to_ollama_tools([make_tool()])
    assert body["messages"][-1] == {"role": "user", "content": "hi?"}


def test_question_and_answer_go_into_the_history():
    _, _, _, engine = run_engine([text_reply("Hello there")])

    assert [m["role"] for m in engine.history] == ["system", "user", "assistant"]


def test_an_empty_question_is_refused_before_anything_is_sent():
    ollama = FakeOllama([text_reply("x")])
    llm, http = make_service(ollama)

    async def go():
        async with http:
            await AiEngine(FakeMCP(), llm).ask("   ")

    with pytest.raises(ValueError):
        asyncio.run(go())
    assert ollama.chats == [] and ollama.shows == []


def test_the_result_carries_metadata():
    replies = [tool_reply(("get_repo_summary", OWNER_REPO), prompt_eval_count=10, eval_count=2), text_reply("done", prompt_eval_count=20, eval_count=5)]

    results, _, _, _ = run_engine(replies, config={"model": "tiny:1b"})

    result = results[0]
    assert (result.model, result.rounds, result.prompt_tokens, result.completion_tokens) == ("tiny:1b", 2, 30, 7)
    assert result.duration_ms >= 0 and result.tools_used == ["get_repo_summary"]


# ---- tool calls ----

def test_tool_call_is_run_and_the_result_goes_back_to_the_model():
    replies = [tool_reply(("get_repo_summary", OWNER_REPO)), text_reply("It has 3 stars.")]

    results, ollama, mcp, engine = run_engine(replies, mcp=FakeMCP(texts=["stars: 3"], data={"stars": 3}))

    assert results[0].answer == "It has 3 stars."
    assert mcp.calls == [("get_repo_summary", OWNER_REPO)]
    assert ollama.chats[1]["messages"][-1] == {"role": "tool", "tool_name": "get_repo_summary", "content": "stars: 3"}
    execution = results[0].tool_executions[0]
    assert (execution.tool, execution.status, execution.ok, execution.round) == ("get_repo_summary", "ok", True, 1)
    assert execution.result_text == "stars: 3" and execution.data == {"stars": 3}
    # the model's own tool call is kept in the history in the form Ollama expects
    assert engine.history[2]["tool_calls"] == [{"function": {"name": "get_repo_summary", "arguments": OWNER_REPO}}]


def test_made_up_arguments_never_reach_the_server():
    replies = [tool_reply(("get_repo_summary", {**OWNER_REPO, "stars": None, "language": "x"})), text_reply("done")]

    results, _, mcp, _ = run_engine(replies)

    assert mcp.calls == [("get_repo_summary", OWNER_REPO)]
    assert results[0].tool_executions[0].arguments == OWNER_REPO


def test_several_tool_calls_in_one_message_run_in_order():
    replies = [tool_reply(("get_repo_summary", {"owner": "a", "repo": "one"}), ("get_repo_summary", {"owner": "b", "repo": "two"})), text_reply("both")]

    results, ollama, mcp, _ = run_engine(replies)

    assert [args["repo"] for _, args in mcp.calls] == ["one", "two"]
    assert [m["role"] for m in ollama.chats[1]["messages"][-2:]] == ["tool", "tool"]
    assert results[0].rounds == 2 and len(results[0].tool_executions) == 2


def test_multi_step_question_runs_tools_over_several_rounds():
    replies = [tool_reply(("get_repo_summary", OWNER_REPO)), tool_reply(("get_repo_summary", with_limit(5))), text_reply("both steps done")]

    results, ollama, mcp, _ = run_engine(replies)

    assert [e.round for e in results[0].tool_executions] == [1, 2]
    assert len(mcp.calls) == 2 and results[0].rounds == 3
    assert [m["role"] for m in ollama.chats[2]["messages"][-4:]] == ["assistant", "tool", "assistant", "tool"]


def test_execution_callback_is_called_for_every_tool():
    seen = []

    run_engine([tool_reply(("get_repo_summary", OWNER_REPO)), text_reply("ok")], on_tool_execution=seen.append)

    assert [e.tool for e in seen] == ["get_repo_summary"]


def test_text_blocks_of_a_result_are_joined():
    _, ollama, _, _ = run_engine([tool_reply(("get_repo_summary", OWNER_REPO)), text_reply("ok")], mcp=FakeMCP(texts=["first", "second"]))

    assert ollama.chats[1]["messages"][-1]["content"] == "first\nsecond"


def test_long_result_is_cut_for_the_model_but_kept_whole_in_the_execution():
    long_text = "x" * 1000

    results, ollama, _, _ = run_engine(
        [tool_reply(("get_repo_summary", OWNER_REPO)), text_reply("ok")], mcp=FakeMCP(texts=[long_text]), config={"max_tool_chars": 200}
    )

    assert "800 more characters" in ollama.chats[1]["messages"][-1]["content"]
    assert results[0].tool_executions[0].result_text == long_text


# ---- empty results, GitHub failures ----

def test_empty_tool_result_is_sent_as_an_explicit_message():
    results, ollama, _, _ = run_engine([tool_reply(("get_repo_summary", OWNER_REPO)), text_reply("nothing found")], mcp=FakeMCP(texts=[]))

    assert ollama.chats[1]["messages"][-1]["content"] == EMPTY_RESULT_TEXT
    assert results[0].answer == "nothing found" and results[0].tool_executions[0].status == "ok"


@pytest.mark.parametrize("texts, data", [(["[]"], None), (["{}"], None), (["  "], None), (["[]"], []), (["something"], [])])
def test_an_empty_list_in_any_form_gets_the_explicit_empty_message(texts, data):
    _, ollama, _, _ = run_engine([tool_reply(("get_repo_summary", OWNER_REPO)), text_reply("none")], mcp=FakeMCP(texts=texts, data=data))

    assert ollama.chats[1]["messages"][-1]["content"] == EMPTY_RESULT_TEXT


def test_a_result_that_only_contains_brackets_inside_text_is_not_empty():
    _, ollama, _, _ = run_engine([tool_reply(("get_repo_summary", OWNER_REPO)), text_reply("ok")], mcp=FakeMCP(texts=["[1]"]))

    assert ollama.chats[1]["messages"][-1]["content"] == "[1]"


def test_a_github_failure_reaches_the_model_and_is_marked_as_a_tool_error():
    mcp = FakeMCP(texts=["GitHub could not find octo/demo."], is_error=True)

    results, ollama, _, _ = run_engine([tool_reply(("get_repo_summary", OWNER_REPO)), text_reply("The repo does not exist.")], mcp=mcp)

    assert ollama.chats[1]["messages"][-1]["content"] == "GitHub could not find octo/demo."
    assert results[0].tool_executions[0].status == "tool_error" and not results[0].tool_executions[0].ok
    assert results[0].answer == "The repo does not exist."


def test_invalid_arguments_go_back_to_the_model_so_it_can_try_again():
    mistake = McpInvalidArgumentsError("get_repo_summary", ["limit: 'x' is not of type 'integer'"])

    results, ollama, _, _ = run_engine([tool_reply(("get_repo_summary", OWNER_REPO)), text_reply("fixed")], mcp=FakeMCP(raises=mistake))

    assert ollama.chats[1]["messages"][-1]["content"] == str(mistake)
    assert results[0].tool_executions[0].status == "invalid_arguments"


def test_a_tool_the_client_does_not_know_is_reported_to_the_model():
    mistake = McpToolNotFoundError("No tool named 'x'.")

    results, _, _, _ = run_engine([tool_reply(("get_repo_summary", OWNER_REPO)), text_reply("ok")], mcp=FakeMCP(raises=mistake))

    assert results[0].tool_executions[0].status == "unknown_tool"


def test_a_tool_timeout_is_told_to_the_model_which_can_explain_it():
    results, ollama, _, _ = run_engine(
        [tool_reply(("get_repo_summary", OWNER_REPO)), text_reply("GitHub is slow, try later")], mcp=FakeMCP(raises=McpTimeoutError("Calling x timed out."))
    )

    assert results[0].tool_executions[0].status == "timeout"
    assert "timed out" in ollama.chats[1]["messages"][-1]["content"]


@pytest.mark.parametrize("lost", [McpConnectionError("The server closed the connection."), McpProtocolError("Bad reply.")])
def test_a_lost_server_stops_the_question_and_leaves_the_history_clean(lost):
    go, engine, _ = run_failing([tool_reply(("get_repo_summary", OWNER_REPO))], mcp=FakeMCP(raises=lost))

    with pytest.raises(type(lost)):
        asyncio.run(go())

    assert [m["role"] for m in engine.history] == ["system"]


# ---- invalid requests of the model ----

def test_unknown_tool_is_never_sent_to_the_server():
    results, ollama, mcp, _ = run_engine([tool_reply(("multiply", {"a": 1})), text_reply("I can't do that")])

    assert mcp.calls == []
    execution = results[0].tool_executions[0]
    assert execution.status == "unknown_tool" and "get_repo_summary" in execution.result_text
    assert "There is no tool named 'multiply'" in ollama.chats[1]["messages"][-1]["content"]


def test_write_tools_are_hidden_from_the_model_and_refused_if_it_asks_anyway():
    mcp = FakeMCP(tools=[make_tool("get_repo_summary"), make_tool("create_issue"), make_tool("delete_branch")])

    results, ollama, mcp, engine = run_engine([tool_reply(("create_issue", {"title": "x"})), text_reply("sorry")], mcp=mcp)

    assert [t["function"]["name"] for t in ollama.chats[0]["tools"]] == ["get_repo_summary"]
    assert engine.tool_names == ["get_repo_summary"]
    assert mcp.calls == [] and results[0].tool_executions[0].status == "unknown_tool"


def test_allowed_tools_limit_what_the_model_can_use():
    mcp = FakeMCP(tools=[make_tool("a"), make_tool("b")])

    _, ollama, _, _ = run_engine([text_reply("ok")], mcp=mcp, allowed_tools=["b"])

    assert [t["function"]["name"] for t in ollama.chats[0]["tools"]] == ["b"]


def test_malformed_tool_call_is_reported_to_the_model_not_run():
    replies = [{"message": {"content": "", "tool_calls": [{"function": {"name": "get_repo_summary", "arguments": "{oops"}}]}}, text_reply("ok")]

    results, ollama, mcp, _ = run_engine(replies)

    assert mcp.calls == [] and results[0].tool_executions[0].status == "malformed"
    assert "not valid JSON" in ollama.chats[1]["messages"][-1]["content"]


def test_a_tool_call_without_a_name_is_reported_not_run():
    replies = [{"message": {"content": "", "tool_calls": [{"function": {"arguments": {}}}]}}, text_reply("ok")]

    results, _, mcp, _ = run_engine(replies)

    assert mcp.calls == [] and results[0].tool_executions[0].status == "malformed"


# ---- loops ----

def test_stops_after_max_rounds_and_keeps_what_was_executed():
    # the model asks with a different limit every time, so it is not a duplicate
    replies = [tool_reply(("get_repo_summary", with_limit(n))) for n in range(1, 20)]

    results, ollama, mcp, _ = run_engine(replies, config={"max_rounds": 3})

    result = results[0]
    assert len(ollama.chats) == 3 and len(mcp.calls) == 3
    assert result.stopped_reason == "max_rounds" and "too many tools" in result.answer
    assert len(result.tool_executions) == 3


def test_the_same_call_twice_is_not_run_twice():
    replies = [tool_reply(("get_repo_summary", OWNER_REPO)), tool_reply(("get_repo_summary", OWNER_REPO)), text_reply("done")]

    results, ollama, mcp, _ = run_engine(replies)

    assert len(mcp.calls) == 1
    assert [e.status for e in results[0].tool_executions] == ["ok", "duplicate"]
    assert "already called" in ollama.chats[2]["messages"][-1]["content"]


def test_argument_order_does_not_hide_a_duplicate():
    replies = [tool_reply(("get_repo_summary", {"owner": "o", "repo": "r"})), tool_reply(("get_repo_summary", {"repo": "r", "owner": "o"})), text_reply("done")]

    _, _, mcp, _ = run_engine(replies)

    assert len(mcp.calls) == 1


def test_tool_budget_takes_the_tools_away_so_the_model_has_to_answer():
    replies = [tool_reply(("get_repo_summary", with_limit(1))), tool_reply(("get_repo_summary", with_limit(2))), text_reply("final answer")]

    results, ollama, mcp, _ = run_engine(replies, config={"max_tool_calls": 2})

    assert len(mcp.calls) == 2
    assert ollama.chats[2]["tools"] == [] and results[0].answer == "final answer" and results[0].stopped_reason == "answered"


def test_a_model_that_ignores_the_budget_is_stopped():
    replies = [tool_reply(("get_repo_summary", with_limit(n))) for n in range(1, 20)]

    results, _, mcp, _ = run_engine(replies, config={"max_tool_calls": 2, "max_rounds": 6})

    assert len(mcp.calls) == 2 and results[0].stopped_reason == "max_tool_calls"
    assert "limit of tool calls" in results[0].answer


def test_calls_beyond_the_budget_in_one_message_are_skipped():
    calls = [("get_repo_summary", with_limit(n)) for n in range(1, 5)]

    results, _, mcp, _ = run_engine([tool_reply(*calls), text_reply("ok")], config={"max_tool_calls": 2})

    assert len(mcp.calls) == 2
    assert [e.status for e in results[0].tool_executions] == ["ok", "ok", "skipped", "skipped"]


# ---- history ----

def test_history_carries_over_to_the_next_question():
    _, ollama, _, _ = run_engine([text_reply("first answer"), text_reply("second answer")], questions=["first?", "second?"])

    sent = [m["content"] for m in ollama.chats[1]["messages"]]
    assert sent[1:] == ["first?", "first answer", "second?"]


def test_reset_forgets_the_conversation():
    _, _, _, engine = run_engine([text_reply("a")])

    engine.reset()

    assert [m["role"] for m in engine.history] == ["system"]


def test_old_questions_are_dropped_whole_when_the_history_is_too_long():
    _, _, _, engine = run_engine([text_reply("a")] * 6, questions=[f"q{n}" for n in range(6)], config={"max_history_messages": 4})

    assert [m["content"] for m in engine.history[1:]] == ["q4", "a", "q5", "a"]


def test_trimming_never_leaves_a_tool_message_without_its_question():
    replies = [tool_reply(("get_repo_summary", OWNER_REPO)), text_reply("a1"), tool_reply(("get_repo_summary", with_limit(1))), text_reply("a2")]

    _, _, _, engine = run_engine(replies, questions=["q1", "q2"], config={"max_history_messages": 4})

    assert engine.history[1]["role"] == "user" and engine.history[1]["content"] == "q2"
    assert [m["role"] for m in engine.history[1:]] == ["user", "assistant", "tool", "assistant"]


def test_one_huge_question_is_kept_whole():
    replies = [tool_reply(("get_repo_summary", with_limit(n))) for n in range(1, 4)] + [text_reply("done")]

    _, _, _, engine = run_engine(replies, config={"max_history_messages": 4})

    assert len(engine.history) == 9 and engine.history[1]["role"] == "user"


# ---- model failures ----

def test_missing_model_gives_a_clear_message_with_the_fix():
    ollama = FakeOllama([text_reply("x")], show_status=404)
    llm, http = make_service(ollama)

    async def go():
        async with http:
            await AiEngine(FakeMCP(), llm).ask("hi?")

    with pytest.raises(OllamaModelNotFoundError) as problem:
        asyncio.run(go())

    assert "ollama pull llama3.2:3b" in str(problem.value) and ollama.chats == []


def test_model_without_tool_support_is_refused_before_the_first_question():
    ollama = FakeOllama([text_reply("x")], capabilities=["completion"])
    llm, http = make_service(ollama, model="plain:1b")

    async def go():
        async with http:
            await AiEngine(FakeMCP(), llm).ask("hi?")

    with pytest.raises(ModelToolSupportError, match="plain:1b"):
        asyncio.run(go())
    assert ollama.chats == []


def test_an_old_ollama_that_lists_no_capabilities_is_accepted():
    ollama = FakeOllama([text_reply("fine")], capabilities=None)
    llm, http = make_service(ollama)

    async def go():
        async with http:
            return await AiEngine(FakeMCP(), llm).ask("hi?")

    assert asyncio.run(go()).answer == "fine"


def test_the_model_is_checked_once_not_for_every_question():
    _, ollama, _, _ = run_engine([text_reply("a"), text_reply("b")], questions=["q1", "q2"])

    assert len(ollama.shows) == 1


def test_ollama_not_running_gives_a_clear_message_after_the_retries():
    attempts = []

    def refuse(request):
        attempts.append(request)
        raise httpx.ConnectError("refused", request=request)

    llm, http = make_service(refuse, retries=2)

    async def go():
        async with http:
            await AiEngine(FakeMCP(), llm).ask("hi?")

    with pytest.raises(OllamaConnectionError, match="Can't reach Ollama at http://localhost:11434"):
        asyncio.run(go())
    assert len(attempts) == 3


def test_a_connection_error_is_retried_and_a_later_try_can_work():
    state = {"n": 0}

    def flaky(request):
        state["n"] += 1
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": ["tools"]})
        if state["n"] == 2:
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(200, json=text_reply("worked"))

    llm, http = make_service(flaky, retries=2)

    async def go():
        async with http:
            return await AiEngine(FakeMCP(), llm).ask("hi?")

    assert asyncio.run(go()).answer == "worked" and state["n"] == 3


def test_a_server_error_is_retried_then_reported():
    go, _, ollama = run_failing([server_error], config={"retries": 2})

    with pytest.raises(OllamaResponseError, match="crashed"):
        asyncio.run(go())

    assert len(ollama.chats) == 3


def test_a_client_error_is_not_retried():
    go, _, ollama = run_failing([bad_request], config={"retries": 2})

    with pytest.raises(OllamaResponseError, match="bad request"):
        asyncio.run(go())

    assert len(ollama.chats) == 1


def test_a_timeout_is_not_retried_and_says_how_to_raise_the_limit():
    def slow(request):
        raise httpx.ReadTimeout("too slow", request=request)

    go, _, ollama = run_failing([slow], config={"retries": 2, "timeout": 7})

    with pytest.raises(OllamaTimeoutError, match="OLLAMA_TIMEOUT") as problem:
        asyncio.run(go())

    assert len(ollama.chats) == 1 and "7 s" in str(problem.value)


def test_a_reply_that_is_not_json_is_an_error():
    go, _, _ = run_failing([lambda r: httpx.Response(200, text="<html>proxy</html>")])

    with pytest.raises(OllamaResponseError, match="not valid JSON"):
        asyncio.run(go())


def test_a_reply_without_a_message_is_an_error():
    go, _, _ = run_failing([{"done": True}])

    with pytest.raises(OllamaResponseError, match="without a message"):
        asyncio.run(go())


def test_error_without_a_json_body_still_mentions_the_status():
    go, _, _ = run_failing([lambda r: httpx.Response(400, text="boom")])

    with pytest.raises(OllamaResponseError, match="HTTP 400"):
        asyncio.run(go())


def test_every_model_problem_is_an_ai_engine_error():
    for error in (OllamaConnectionError, OllamaTimeoutError, OllamaModelNotFoundError, OllamaResponseError, ModelToolSupportError):
        assert issubclass(error, AiEngineError)


def test_a_failed_question_leaves_no_trace_but_the_next_one_works():
    ollama = FakeOllama([bad_request, text_reply("second answer")])
    llm, http = make_service(ollama, retries=0)

    async def go():
        async with http:
            engine = AiEngine(FakeMCP(), llm)
            with pytest.raises(OllamaResponseError):
                await engine.ask("first?")
            return await engine.ask("second?"), engine

    result, engine = asyncio.run(go())

    assert result.answer == "second answer"
    assert [m["content"] for m in ollama.chats[1]["messages"]][1:] == ["second?"]
    assert [m["role"] for m in engine.history] == ["system", "user", "assistant"]


def test_error_in_a_later_round_removes_the_whole_exchange():
    go, engine, ollama = run_failing([tool_reply(("get_repo_summary", OWNER_REPO)), bad_request], config={"retries": 0})

    with pytest.raises(OllamaResponseError):
        asyncio.run(go())

    assert len(ollama.chats) == 2 and [m["role"] for m in engine.history] == ["system"]


def test_questions_are_answered_one_at_a_time():
    order = []

    class SlowMCP(FakeMCP):
        async def call_tool(self, name, arguments=None):
            order.append(("start", arguments["limit"]))
            await asyncio.sleep(0.01)
            order.append(("end", arguments["limit"]))
            return await super().call_tool(name, arguments)

    def handler(request):
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": ["tools"]})
        last = json.loads(request.content)["messages"][-1]
        if last["role"] == "user":
            return httpx.Response(200, json=tool_reply(("get_repo_summary", with_limit(int(last["content"])))))
        return httpx.Response(200, json=text_reply("ok"))

    llm, http = make_service(handler)

    async def go():
        async with http:
            engine = AiEngine(SlowMCP(), llm)
            await asyncio.gather(engine.ask("1"), engine.ask("2"))

    asyncio.run(go())

    assert order == [("start", 1), ("end", 1), ("start", 2), ("end", 2)]


# ---- restoring an earlier conversation ----

def test_an_earlier_conversation_can_be_restored_and_is_sent_with_the_next_question():
    ollama = FakeOllama([text_reply("second answer")])
    llm, http = make_service(ollama)

    async def go():
        async with http:
            engine = AiEngine(FakeMCP(), llm)
            engine.restore_history([
                {"role": "user", "content": "first?"}, {"role": "assistant", "content": "first answer"},
                {"role": "tool", "content": "ignored"}, {"role": "user", "content": 5},
            ])
            return await engine.ask("second?")

    asyncio.run(go())

    assert [m["content"] for m in ollama.chats[0]["messages"]][1:] == ["first?", "first answer", "second?"]


def test_a_restored_conversation_is_trimmed_to_the_history_limit():
    llm, http = make_service(FakeOllama([text_reply("x")]), max_history_messages=4)
    engine = AiEngine(FakeMCP(), llm)

    engine.restore_history([{"role": r, "content": f"m{n}"} for n, r in enumerate(["user", "assistant"] * 5)])

    assert [m["content"] for m in engine.history[1:]] == ["m6", "m7", "m8", "m9"]
    asyncio.run(http.aclose())
