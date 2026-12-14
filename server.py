"""GitHub Intelligence MCP server (first version).

This file creates an MCP server and registers one simple tool, so we can learn
the structure before adding real GitHub features.
"""

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

import github_client

# The server object. The name is what AI clients see when they connect.
mcp = MCPServer("github-intelligence")


@mcp.tool()
def hello(name: str) -> str:
    """Greet someone by name. Used to check that the server works."""
    return f"Hello, {name}! The GitHub Intelligence server is running."


@mcp.tool()
async def get_repo_summary(owner: str, repo: str) -> dict:
    """Get a summary of a public GitHub repository.

    Returns its description, main language, stars, forks, open issues,
    license, topics and last activity date.

    Args:
        owner: The account that owns the repository, e.g. "python".
        repo: The repository name, e.g. "cpython".
    """
    try:
        return await github_client.get_repo_summary(owner, repo)
    except github_client.GitHubError as exc:
        # ToolError = an expected failure: the AI sees our message (any other
        # exception is treated as a crash and the message is hidden).
        raise ToolError(str(exc)) from exc


@mcp.tool()
async def list_open_issues(owner: str, repo: str, limit: int = 10) -> list[dict]:
    """List the open issues of a public GitHub repository (pull requests excluded).

    Returns each issue's number, title, link, author, labels, comment count
    and dates, most recently created first.

    Args:
        owner: The account that owns the repository, e.g. "python".
        repo: The repository name, e.g. "cpython".
        limit: How many issues to return, from 1 to 30 (default 10).
    """
    try:
        return await github_client.list_open_issues(owner, repo, limit)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


if __name__ == "__main__":
    # stdio transport: the AI client starts this program and talks to it
    # through its standard input and output.
    mcp.run()
