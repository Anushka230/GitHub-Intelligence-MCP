"""Entry point of the GitHub Intelligence MCP server (stdio).

The tools live in the tools package, GitHub communication in github_client.py.
"""

from mcp.server.mcpserver import MCPServer

from tools import register_all

mcp = MCPServer("github-intelligence")
register_all(mcp)


@mcp.tool()
def hello(name: str) -> str:
    """Say hello. Only used to check the server is running."""
    return f"Hello, {name}! The GitHub Intelligence server is running."


if __name__ == "__main__":
    mcp.run()
