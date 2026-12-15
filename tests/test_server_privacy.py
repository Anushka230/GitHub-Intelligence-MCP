# these go through the real MCP tool (server.py), not only github_client,
# because the MCP layer converts argument types before our code runs

import asyncio

import httpx
import pytest
from mcp import Client

import github_client
import server

REAL_ASYNC_CLIENT = httpx.AsyncClient


@pytest.fixture(autouse=True)
def fake_token(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "test-token-abc123")


def fake_github_with_a_private_repo(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        items = [
            {
                "name": "open-repo", "html_url": "u", "description": None, "language": None,
                "stargazers_count": 0, "private": False, "fork": False, "archived": False,
                "updated_at": "2026-01-01T00:00:00Z",
            },
            {
                "name": "secret-repo", "html_url": "u", "description": None, "language": None,
                "stargazers_count": 0, "private": True, "fork": False, "archived": False,
                "updated_at": "2026-01-01T00:00:00Z",
            },
        ]
        return httpx.Response(200, json=items)

    def fake_client(**kwargs):
        return REAL_ASYNC_CLIENT(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(github_client.httpx, "AsyncClient", fake_client)
    return seen


def call_tool(arguments):
    async def go():
        async with Client(server.mcp) as client:
            return await client.call_tool("list_my_repos", arguments)

    return asyncio.run(go())


def all_text(result):
    # a list result comes back as one text block per item
    return "\n".join(block.text for block in result.content)


def test_default_returns_public_repos_only(monkeypatch):
    fake_github_with_a_private_repo(monkeypatch)

    result = call_tool({})

    assert not result.is_error
    assert "secret-repo" not in all_text(result)
    assert "open-repo" in all_text(result)


def test_real_true_unlocks_private_repos(monkeypatch):
    seen = fake_github_with_a_private_repo(monkeypatch)

    result = call_tool({"include_private": True})

    assert not result.is_error
    assert "secret-repo" in all_text(result)
    assert seen[0].url.params["visibility"] == "all"


def test_real_false_stays_public(monkeypatch):
    fake_github_with_a_private_repo(monkeypatch)

    result = call_tool({"include_private": False})

    assert "secret-repo" not in all_text(result)


@pytest.mark.parametrize("sloppy", ["yes", "true", "True", "1", "on", 1])
def test_text_or_number_does_not_unlock_private_repos(monkeypatch, sloppy):
    seen = fake_github_with_a_private_repo(monkeypatch)

    result = call_tool({"include_private": sloppy})

    assert result.is_error
    assert "secret-repo" not in all_text(result)
    assert seen == []  # refused before any request to GitHub
