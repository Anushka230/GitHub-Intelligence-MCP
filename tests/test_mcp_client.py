# McpClient against real MCP servers over stdio (a stub that can fail, hang and crash, and the GitHub
# server itself, which needs no network for discovery), plus the in-process path with fake GitHub answers

import asyncio
import logging
import sys
import time
from pathlib import Path

import httpx
import pytest
from pydantic import BaseModel

import server
import stub_mcp_server
from fake_github import use_fake_github
from mcp_client import (
    McpClient,
    McpConnectionError,
    McpInvalidArgumentsError,
    McpNotConnectedError,
    McpTimeoutError,
    McpToolError,
    McpToolNotFoundError,
    ServerConfig,
    github_server_config,
)
from mcp_client.servers import github_server_environment
from models import BranchRow

STUB = str(Path(__file__).parent / "stub_mcp_server.py")

GITHUB_TOOLS = {
    "get_repositories", "get_repository_details", "search_repositories", "get_repository_languages",
    "get_issue_counts", "list_issues", "get_issue_details", "search_issues", "get_old_issues",
    "get_issues_by_label", "get_issues_by_assignee", "get_pull_requests", "get_pull_request_details",
    "get_pull_request_files", "get_commits", "get_commit_details", "get_branches", "get_file_content",
    "search_code",
}


def stub_config(**overrides):
    return ServerConfig(name="stub", command=sys.executable, args=[STUB], **overrides)


def embedded_stub(**timeouts):
    # the same stub in this process: no subprocess to start, so tool behaviour is tested quickly.
    # The stdio tests (lifecycle, crash, hang) start the real process.
    return McpClient.for_server(stub_mcp_server.mcp, name="stub", **timeouts)


def python_config(code, **overrides):
    return ServerConfig(name="broken", command=sys.executable, args=["-c", code], **overrides)


class Item(BaseModel):
    name: str
    size: int


# -- connection lifecycle ----------------------------------------------------


def test_connect_and_close_change_the_state_and_the_registry():
    async def scenario():
        client = McpClient(stub_config())
        assert not client.connected
        await client.connect()
        state = (client.connected, len(client.registry))
        await client.close()
        return state, client.connected, len(client.registry)

    connected, after_close_connected, after_close_tools = asyncio.run(scenario())

    assert connected == (True, 6)
    assert after_close_connected is False
    assert after_close_tools == 0


def test_async_with_connects_and_closes():
    async def scenario():
        async with McpClient(stub_config()) as client:
            inside = client.connected
        return inside, client.connected

    assert asyncio.run(scenario()) == (True, False)


def test_connect_twice_and_close_twice_are_harmless():
    async def scenario():
        client = McpClient(stub_config())
        await client.connect()
        await client.connect()
        result = await client.call_tool("echo", {"text": "still works"})
        await client.close()
        await client.close()
        return result.data

    assert asyncio.run(scenario()) == "still works"


def test_a_client_can_connect_again_after_close():
    async def scenario():
        client = McpClient(stub_config())
        await client.connect()
        await client.close()
        await client.connect()
        result = await client.call_tool("add", {"a": 2, "b": 3})
        await client.close()
        return result.data

    assert asyncio.run(scenario()) == 5


def test_calls_before_connect_say_not_connected():
    client = McpClient(stub_config())

    with pytest.raises(McpNotConnectedError, match="connect"):
        asyncio.run(client.call_tool("echo", {"text": "x"}))
    with pytest.raises(McpNotConnectedError):
        asyncio.run(client.list_tools())


def test_a_command_that_does_not_exist_is_a_connection_error():
    config = ServerConfig(name="missing", command="no-such-program-for-the-tests")

    with pytest.raises(McpConnectionError, match="start the server"):
        asyncio.run(McpClient(config).connect())


def test_a_server_that_exits_at_once_is_a_connection_error():
    with pytest.raises(McpConnectionError):
        asyncio.run(McpClient(python_config("pass", connect_timeout=15)).connect())


def test_a_server_that_never_answers_times_out_and_is_stopped():
    config = python_config("import time; time.sleep(60)", connect_timeout=1)
    started = time.perf_counter()

    with pytest.raises(McpTimeoutError, match="Connecting"):
        asyncio.run(McpClient(config).connect())

    assert time.perf_counter() - started < 10  # it did not wait for the sleeping process


def test_a_failed_connect_leaves_the_client_usable_for_another_try():
    async def scenario():
        client = McpClient(python_config("pass", connect_timeout=15))
        with pytest.raises(McpConnectionError):
            await client.connect()
        return client.connected, len(client.registry)

    assert asyncio.run(scenario()) == (False, 0)


# -- discovery ---------------------------------------------------------------


def test_discovery_returns_names_descriptions_and_schemas():
    async def scenario():
        async with embedded_stub() as client:
            return await client.list_tools()

    tools = {tool.name: tool for tool in asyncio.run(scenario())}

    assert set(tools) == {"echo", "add", "items", "fail", "slow", "die"}
    assert tools["echo"].description == "Return the text unchanged."
    assert tools["echo"].input_schema["required"] == ["text"]
    assert tools["items"].output_schema is not None
    assert {tool.server for tool in tools.values()} == {"stub"}


def test_refresh_asks_the_server_again():
    async def scenario():
        async with embedded_stub() as client:
            client.registry.remove_server("stub")
            emptied = len(await client.list_tools())
            refreshed = len(await client.list_tools(refresh=True))
            return emptied, refreshed

    assert asyncio.run(scenario()) == (0, 6)


def test_the_github_server_exposes_all_19_tools_and_hello():
    async def scenario():
        async with McpClient(github_server_config(connect_timeout=60)) as client:
            tools = await client.list_tools()
            hello = await client.call_tool("hello", {"name": "client"})
            return {tool.name for tool in tools}, hello

    names, hello = asyncio.run(scenario())

    assert names == GITHUB_TOOLS | {"hello", "list_my_repos"}
    assert not hello.is_error
    assert "running" in hello.data


# -- invocation --------------------------------------------------------------


def test_a_call_returns_structured_data_and_text():
    async def scenario():
        async with embedded_stub() as client:
            return await client.call_tool("echo", {"text": "hello"})

    result = asyncio.run(scenario())

    assert (result.server, result.tool, result.is_error) == ("stub", "echo", False)
    assert result.data == "hello"
    assert result.text == "hello"
    assert result.duration_ms > 0


def test_defaults_of_the_tool_apply():
    async def scenario():
        async with embedded_stub() as client:
            return (await client.call_tool("add", {"a": 4})).data

    assert asyncio.run(scenario()) == 5


def test_numbers_sent_as_text_are_converted_before_the_call():
    async def scenario():
        async with embedded_stub() as client:
            return (await client.call_tool("add", {"a": "4", "b": "5"})).data

    assert asyncio.run(scenario()) == 9


def test_a_list_result_is_unwrapped_and_can_be_parsed_into_models():
    async def scenario():
        async with embedded_stub() as client:
            return await client.call_tool("items", {"count": 3})

    result = asyncio.run(scenario())

    assert result.data[1] == {"name": "item-1", "size": 10}
    assert result.parse(list[Item]) == [Item(name=f"item-{n}", size=n * 10) for n in range(3)]


def test_calls_can_run_at_the_same_time():
    async def scenario():
        async with embedded_stub() as client:
            results = await asyncio.gather(*(client.call_tool("echo", {"text": f"n{n}"}) for n in range(8)))
            return [result.data for result in results]

    assert asyncio.run(scenario()) == [f"n{n}" for n in range(8)]


# -- errors ------------------------------------------------------------------


def test_a_failing_tool_comes_back_as_an_error_result_not_an_exception():
    async def scenario():
        async with embedded_stub() as client:
            result = await client.call_tool("fail")
            still_works = await client.call_tool("echo", {"text": "after"})
            return result, still_works.data

    result, after = asyncio.run(scenario())

    assert result.is_error
    assert result.text == "boom, on purpose"
    assert result.data is None
    assert after == "after"
    with pytest.raises(McpToolError, match="boom"):
        result.raise_for_error()


def test_an_unknown_tool_is_refused_before_anything_is_sent():
    async def scenario():
        async with embedded_stub() as client:
            await client.call_tool("no_such_tool", {})

    with pytest.raises(McpToolNotFoundError, match="no_such_tool"):
        asyncio.run(scenario())


@pytest.mark.parametrize(
    "tool, arguments, expected",
    [
        ("echo", {}, "text"),
        ("echo", {"text": 5}, "text"),
        ("add", {"a": "one"}, "a"),
        ("add", {"b": 2}, "a"),
    ],
)
def test_invalid_arguments_are_refused_with_the_argument_named(tool, arguments, expected):
    async def scenario():
        async with embedded_stub() as client:
            await client.call_tool(tool, arguments)

    with pytest.raises(McpInvalidArgumentsError) as caught:
        asyncio.run(scenario())

    assert expected in caught.value.problems[0]
    assert caught.value.tool == tool


def test_a_slow_call_times_out_and_the_client_stays_usable():
    async def scenario():
        async with embedded_stub() as client:
            with pytest.raises(McpTimeoutError, match="slow"):
                await client.call_tool("slow", {"seconds": 5}, timeout=0.5)
            return client.connected, (await client.call_tool("echo", {"text": "next"})).data

    assert asyncio.run(scenario()) == (True, "next")


def test_the_call_timeout_of_the_config_is_used_by_default():
    async def scenario():
        async with embedded_stub(call_timeout=0.5) as client:
            await client.call_tool("slow", {"seconds": 5})

    with pytest.raises(McpTimeoutError):
        asyncio.run(scenario())


def test_a_server_that_dies_during_a_call_is_a_connection_error_and_the_client_lets_go():
    async def scenario():
        client = McpClient(stub_config())
        await client.connect()
        with pytest.raises(McpConnectionError):
            await client.call_tool("die")
        state = (client.connected, len(client.registry))
        with pytest.raises(McpNotConnectedError):
            await client.call_tool("echo", {"text": "x"})
        return state

    assert asyncio.run(scenario()) == (False, 0)


def test_after_a_crash_the_client_can_connect_to_a_fresh_server():
    async def scenario():
        client = McpClient(stub_config())
        await client.connect()
        with pytest.raises(McpConnectionError):
            await client.call_tool("die")
        await client.connect()
        result = await client.call_tool("echo", {"text": "back"})
        await client.close()
        return result.data

    assert asyncio.run(scenario()) == "back"


# -- logging and secrets -----------------------------------------------------


def test_calls_are_logged_with_tool_status_and_duration(caplog):
    caplog.set_level(logging.INFO, logger="mcp_client")

    async def scenario():
        async with embedded_stub() as client:
            await client.call_tool("echo", {"text": "hello"})
            await client.call_tool("fail")

    asyncio.run(scenario())
    text = caplog.text

    assert "connected: server=stub tools=6" in text
    assert "tool call started: server=stub tool=echo arguments=['text']" in text
    assert "tool call finished: server=stub tool=echo status=ok" in text
    assert "tool call finished: server=stub tool=fail status=tool_error" in text
    assert "duration_ms=" in text
    assert "closed: server=stub" in text


def test_failures_are_logged_as_errors(caplog):
    caplog.set_level(logging.INFO, logger="mcp_client")

    async def scenario():
        async with McpClient(stub_config()) as client:
            with pytest.raises(McpConnectionError):
                await client.call_tool("die")

    asyncio.run(scenario())

    failed = [record for record in caplog.records if "tool call failed" in record.getMessage()]
    assert failed and failed[0].levelno == logging.ERROR
    assert "tool=die" in failed[0].getMessage()


def test_argument_values_and_the_environment_are_never_logged(caplog):
    caplog.set_level(logging.DEBUG, logger="mcp_client")
    config = stub_config(env={"GITHUB_TOKEN": "ghp_SECRET_FOR_THE_LOG_TEST"})

    async def scenario():
        async with McpClient(config) as client:
            await client.call_tool("echo", {"text": "private-search-words"})
            await client.call_tool("die")

    with pytest.raises(McpConnectionError):
        asyncio.run(scenario())

    assert "private-search-words" not in caplog.text
    assert "ghp_SECRET_FOR_THE_LOG_TEST" not in caplog.text


def test_github_server_environment_passes_only_the_token(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "  ghp_fake  ")
    monkeypatch.setenv("SOMETHING_ELSE", "x")

    assert github_server_environment() == {"GITHUB_TOKEN": "ghp_fake"}
    assert github_server_config().env == {"GITHUB_TOKEN": "ghp_fake"}
    assert "ghp_fake" not in repr(github_server_config())


def test_github_server_environment_is_empty_without_a_token(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    assert github_server_environment() == {}


# -- the GitHub server in the same process, with fake GitHub answers ---------


def test_in_process_server_returns_typed_github_data(monkeypatch):
    commit = {"sha": "abcdef0123456789abcdef0123456789abcdef01", "url": "https://example.test"}
    use_fake_github(
        monkeypatch,
        lambda request: httpx.Response(200, json=[{"name": "main", "protected": True, "commit": commit}]),
    )

    async def scenario():
        async with McpClient.for_server(server.mcp, name="github") as client:
            return await client.call_tool("get_branches", {"owner": "octo", "repo": "demo"})

    result = asyncio.run(scenario())

    assert result.server == "github"
    assert result.parse(list[BranchRow]) == [BranchRow(name="main", protected=True, sha="abcdef0")]


def test_in_process_server_errors_keep_their_message_and_never_the_token(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_SECRET_FOR_THE_ERROR_TEST")
    use_fake_github(monkeypatch, lambda request: httpx.Response(404, json={"message": "Not Found"}))

    async def scenario():
        async with McpClient.for_server(server.mcp) as client:
            return await client.call_tool("get_branches", {"owner": "octo", "repo": "missing"})

    result = asyncio.run(scenario())

    assert result.is_error
    assert "missing" in result.text
    assert "ghp_SECRET_FOR_THE_ERROR_TEST" not in result.text


def test_in_process_server_checks_arguments_with_the_real_schema():
    async def scenario():
        async with McpClient.for_server(server.mcp) as client:
            await client.call_tool("get_branches", {"owner": 5})

    with pytest.raises(McpInvalidArgumentsError) as caught:
        asyncio.run(scenario())

    assert any("repo" in problem for problem in caught.value.problems)
