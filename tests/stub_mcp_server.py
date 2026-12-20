# a tiny MCP server over stdio for the client tests: it can succeed, fail, hang and crash on demand,
# which the real GitHub server cannot do without a network

import asyncio
import os

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel

mcp = MCPServer("stub")


class Item(BaseModel):
    name: str
    size: int


@mcp.tool()
def echo(text: str) -> str:
    """Return the text unchanged."""
    return text


@mcp.tool()
def add(a: int, b: int = 1) -> int:
    """Add two whole numbers."""
    return a + b


@mcp.tool()
def items(count: int = 2) -> list[Item]:
    """Return `count` items."""
    return [Item(name=f"item-{n}", size=n * 10) for n in range(count)]


@mcp.tool()
def fail() -> str:
    """Always reports a failure."""
    raise ToolError("boom, on purpose")


@mcp.tool()
async def slow(seconds: float) -> str:
    """Answer after `seconds`."""
    await asyncio.sleep(seconds)
    return "done"


@mcp.tool()
def die() -> str:
    """Kill the server process without answering."""
    os._exit(3)


if __name__ == "__main__":
    mcp.run()
