"""GitHub Intelligence MCP server (first version).

This file creates an MCP server and registers one simple tool, so we can learn
the structure before adding real GitHub features.
"""

from mcp.server.mcpserver import MCPServer

# The server object. The name is what AI clients see when they connect.
mcp = MCPServer("github-intelligence")


@mcp.tool()
def hello(name: str) -> str:
    """Greet someone by name. Used to check that the server works."""
    return f"Hello, {name}! The GitHub Intelligence server is running."


if __name__ == "__main__":
    # stdio transport: the AI client starts this program and talks to it
    # through its standard input and output.
    mcp.run()
