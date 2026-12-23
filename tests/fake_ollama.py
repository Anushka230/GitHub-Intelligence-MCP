# a fake Ollama (httpx.MockTransport) and a fake MCP client for the AI engine tests

import json
from types import SimpleNamespace

import httpx

from ai_engine import AiConfig, OllamaService
from mcp_client import ToolInfo

# the real class, taken now: some tests replace httpx.AsyncClient to fake GitHub
REAL_ASYNC_CLIENT = httpx.AsyncClient

REPO_SCHEMA = {
    "type": "object",
    "properties": {"owner": {"type": "string"}, "repo": {"type": "string"}, "limit": {"type": "integer"}},
    "required": ["owner", "repo"],
}


def make_tool(name="get_repo_summary", description="Gets a repo.", schema=REPO_SCHEMA):
    return ToolInfo(server="fake", name=name, description=description, input_schema=schema)


def text_reply(text, **extra):
    return {"message": {"role": "assistant", "content": text}, **extra}


def tool_reply(*calls, **extra):
    return {
        "message": {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"function": {"name": n, "arguments": a}} for n, a in calls],
        },
        **extra,
    }


class FakeOllama:
    """Answers /api/chat with `replies` one by one (the last one repeats) and records every request.

    A reply is a JSON body, an exception to raise, or a function (request) -> httpx.Response.
    """

    def __init__(self, replies, capabilities=("completion", "tools"), show_status=200):
        self.replies = list(replies)
        self.capabilities = None if capabilities is None else list(capabilities)
        self.show_status = show_status
        self.chats = []
        self.shows = []

    def __call__(self, request):
        body = json.loads(request.content)
        if request.url.path == "/api/show":
            self.shows.append(body)
            if self.show_status != 200:
                return httpx.Response(self.show_status, json={"error": "model not found"})
            return httpx.Response(200, json={"capabilities": self.capabilities})
        self.chats.append(body)
        reply = self.replies[min(len(self.chats) - 1, len(self.replies) - 1)]
        if isinstance(reply, Exception):
            raise reply
        if callable(reply):
            return reply(request)
        return httpx.Response(200, json=reply)


def make_service(handler, **config):
    config.setdefault("retry_delay", 0)
    http = REAL_ASYNC_CLIENT(transport=httpx.MockTransport(handler))
    return OllamaService(AiConfig(**config), http=http), http


class FakeMCP:
    """Stands in for McpClient, remembers every call it gets."""

    def __init__(self, tools=None, texts=None, is_error=False, raises=None, data=None):
        self.tools = [make_tool()] if tools is None else tools
        self.texts = ["tool result"] if texts is None else texts
        self.is_error = is_error
        self.raises = raises
        self.data = data
        self.calls = []

    async def list_tools(self):
        return self.tools

    async def call_tool(self, name, arguments=None):
        self.calls.append((name, arguments))
        if self.raises is not None:
            raise self.raises
        return SimpleNamespace(text="\n".join(self.texts), is_error=self.is_error, data=self.data)
