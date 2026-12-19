"""Error translation shared by every MCP tool."""

import functools
from collections.abc import Awaitable, Callable
from typing import ParamSpec, TypeVar

from mcp.server.mcpserver.exceptions import ToolError

import github_client

P = ParamSpec("P")
R = TypeVar("R")


def tool_errors(fn: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    """Turn a GitHubError into a ToolError.

    Only ToolError messages reach the model, any other exception is hidden
    behind a generic one. functools.wraps keeps the signature, the return
    annotation and the docstring, which MCP uses for the input and output
    schema and the tool description.
    """

    @functools.wraps(fn)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return await fn(*args, **kwargs)
        except github_client.GitHubError as exc:
            raise ToolError(str(exc)) from exc

    return wrapper
