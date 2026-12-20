"""Exceptions of the MCP client.

Protocol, connection and timeout problems are exceptions. A tool that ran and
reported a failure ("repository not found") is NOT an exception, it comes back
as a ToolResult with is_error set, because an orchestrator has to hand that text
to the model. Call ToolResult.raise_for_error() to turn it into McpToolError.
"""


class McpClientError(Exception):
    """Base class of every error raised by mcp_client."""


class McpConnectionError(McpClientError):
    """The server could not be started, or the connection to it was lost."""


class McpTimeoutError(McpClientError):
    """Connecting or a tool call took longer than its timeout."""


class McpNotConnectedError(McpClientError):
    """The client is not connected, call connect() first."""


class McpProtocolError(McpClientError):
    """The server answered with a JSON-RPC error."""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


class McpToolNotFoundError(McpClientError):
    """No tool with that name is registered."""


class McpAmbiguousToolError(McpClientError):
    """Several servers offer a tool with that name, say which server to use."""


class McpInvalidArgumentsError(McpClientError):
    """The arguments do not match the input schema of the tool.

    Raised before anything is sent to the server. `problems` has one readable
    line per mistake.
    """

    def __init__(self, tool: str, problems: list[str]) -> None:
        super().__init__(f"Invalid arguments for {tool}: " + "; ".join(problems))
        self.tool = tool
        self.problems = problems


class McpToolError(McpClientError):
    """A tool ran and reported a failure, see ToolResult.raise_for_error()."""

    def __init__(self, tool: str, message: str) -> None:
        super().__init__(message)
        self.tool = tool


class McpResponseError(McpClientError):
    """The structured result of a tool does not have the expected shape."""
