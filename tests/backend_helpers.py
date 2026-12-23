# helpers for the backend tests: an app with a temporary SQLite file, the real GitHub MCP server in the
# same process, fake GitHub answers and a fake Ollama

import tempfile
from contextlib import contextmanager
from pathlib import Path

import httpx
from fake_github import use_fake_github
from fake_ollama import FakeOllama, make_service, text_reply
from fastapi.testclient import TestClient

import server
from ai_engine import AiConfig
from backend.config import Settings
from backend.main import create_app
from mcp_client import McpClient, McpConnectionError

API = "/api/v1"

ISSUE = {
    "number": 1, "title": "Bug 1", "state": "open", "html_url": "https://github.com/octo/demo/issues/1",
    "user": {"login": "alice"}, "assignees": [], "labels": [{"name": "bug"}], "comments": 0,
    "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-02-01T00:00:00Z", "closed_at": None,
}


def settings_for(directory, **overrides):
    return Settings(database_url=f"sqlite+aiosqlite:///{Path(directory).as_posix()}/test.db", log_format="text", **overrides)


def real_server_client():
    return McpClient.for_server(server.mcp, name="github")


@contextmanager
def backend(replies=None, *, directory=None, factory=real_server_client, settings=None, ollama=None, **setting_overrides):
    """Yields (TestClient, FakeOllama). The app runs its real lifespan."""
    ollama = ollama or FakeOllama(replies or [text_reply("an answer")])
    llm, http = make_service(ollama, retries=0)
    directory = directory or tempfile.mkdtemp()
    app = create_app(
        settings or settings_for(directory, **setting_overrides),
        mcp_factory=factory,
        llm=llm,
        ai_config=AiConfig(retry_delay=0, retries=0),
        configure_logging=False,
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        client.ollama = ollama
        client.directory = directory
        yield client, ollama


def github_answers(monkeypatch, handler):
    use_fake_github(monkeypatch, handler)


def json_reply(payload, status=200, headers=None):
    return lambda request: httpx.Response(status, json=payload, headers=headers)


class FlakyMcpClient:
    """A stand-in for McpClient whose server can be 'lost'. Calls go to a real in-process client."""

    created = 0

    def __init__(self, fail_connect=False):
        self.fail_connect = fail_connect
        self._inner = real_server_client()
        self.lost = False
        self.visible = False  # True: connected also turns False, like a client that noticed the loss
        FlakyMcpClient.created += 1

    name = "github"

    @property
    def connected(self):
        return not (self.lost and self.visible) and self._inner.connected

    async def connect(self):
        if self.fail_connect:
            raise McpConnectionError("Could not start the server (FileNotFoundError).")
        await self._inner.connect()

    async def close(self):
        await self._inner.close()

    async def list_tools(self, *, refresh=False):
        if self.lost:
            raise McpConnectionError("The server closed the connection.")
        return await self._inner.list_tools(refresh=refresh)

    async def call_tool(self, name, arguments=None, **kwargs):
        if self.lost:
            raise McpConnectionError("The server closed the connection.")
        return await self._inner.call_tool(name, arguments, **kwargs)
