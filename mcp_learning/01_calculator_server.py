from datetime import datetime

from mcp.server.mcpserver import MCPServer

mcp = MCPServer("calculator")


@mcp.tool()
def add(a: float, b: float) -> float:
    """Add two numbers and return the sum."""
    return a + b


@mcp.tool()
def current_time() -> str:
    """Get the current date and time on this computer, with its time zone offset."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


if __name__ == "__main__":
    # stdio: the client starts this file and talks to it through stdin/stdout,
    # so never print() in here, it would break the messages
    mcp.run()
