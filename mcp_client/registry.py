"""The tools a client has discovered, from one server or several."""

from collections.abc import Iterable, Iterator

from mcp_client.errors import McpAmbiguousToolError, McpToolNotFoundError
from mcp_client.models import ToolInfo


class ToolRegistry:
    """Tools by server and name. Holds no connection, only descriptions.

    Two servers may offer a tool with the same name. get() without a server then
    raises McpAmbiguousToolError instead of picking one silently.
    """

    def __init__(self) -> None:
        self._tools: dict[tuple[str, str], ToolInfo] = {}

    def replace_server(self, server: str, tools: Iterable[ToolInfo]) -> None:
        """Forget the tools of `server` and store the new list."""
        self.remove_server(server)
        for tool in tools:
            self._tools[(server, tool.name)] = tool

    def remove_server(self, server: str) -> None:
        for key in [key for key in self._tools if key[0] == server]:
            del self._tools[key]

    def get(self, name: str, server: str | None = None) -> ToolInfo:
        if server is not None:
            try:
                return self._tools[(server, name)]
            except KeyError:
                raise McpToolNotFoundError(f"Server '{server}' has no tool '{name}'.") from None
        matches = [tool for tool in self._tools.values() if tool.name == name]
        if not matches:
            raise McpToolNotFoundError(f"No tool named '{name}'.")
        if len(matches) > 1:
            servers = ", ".join(sorted(tool.server for tool in matches))
            raise McpAmbiguousToolError(f"Tool '{name}' exists on several servers ({servers}), pass server=.")
        return matches[0]

    def tools(self, server: str | None = None) -> list[ToolInfo]:
        return [tool for tool in self._tools.values() if server in (None, tool.server)]

    def names(self, server: str | None = None) -> list[str]:
        return sorted(tool.name for tool in self.tools(server))

    def __contains__(self, name: object) -> bool:
        return any(tool.name == name for tool in self._tools.values())

    def __len__(self) -> int:
        return len(self._tools)

    def __iter__(self) -> Iterator[ToolInfo]:
        return iter(list(self._tools.values()))
