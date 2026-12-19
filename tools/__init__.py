"""MCP tool definitions, one module per group of tools.

Each module lists its tools in TOOLS. Tools only translate between MCP and
github_client, all GitHub communication stays in github_client.py.
"""

from collections.abc import Callable

from mcp.server.mcpserver import MCPServer

from tools import code, issues, pull_requests, repositories

TOOL_MODULES = (repositories, issues, pull_requests, code)

# tool name -> function, for registration and for tests
ALL_TOOLS: dict[str, Callable] = {fn.__name__: fn for module in TOOL_MODULES for fn in module.TOOLS}


def register_all(mcp: MCPServer) -> None:
    for tool in ALL_TOOLS.values():
        mcp.add_tool(tool)
