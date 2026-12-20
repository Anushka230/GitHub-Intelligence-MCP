"""Typed descriptions of tools and of their results."""

import json
from typing import Any, TypeVar

from mcp import types
from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError

from mcp_client.errors import McpResponseError, McpToolError

T = TypeVar("T")


class ToolInfo(BaseModel):
    """One tool of one server, as the server describes it."""

    model_config = ConfigDict(frozen=True)

    server: str
    name: str
    description: str = ""
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None = None

    @classmethod
    def from_mcp(cls, server: str, tool: types.Tool) -> "ToolInfo":
        return cls(
            server=server,
            name=tool.name,
            description=tool.description or "",
            input_schema=tool.input_schema,
            output_schema=tool.output_schema,
        )


def _text_of(raw: types.CallToolResult) -> str:
    return "\n".join(block.text for block in raw.content if isinstance(block, types.TextContent))


def _structured_of(raw: types.CallToolResult) -> Any:
    data = raw.structured_content
    # the SDK wraps results that are not objects (a list, a string) as {"result": ...}
    if isinstance(data, dict) and set(data) == {"result"}:
        return data["result"]
    return data


def _error_message(tool: str, text: str) -> str:
    # the server prefixes failures with "Error executing tool <name>: ", the reader only needs the rest
    prefix = f"Error executing tool {tool}: "
    return text[len(prefix):] if text.startswith(prefix) else text


class ToolResult(BaseModel):
    """What a tool call returned.

    text is always set. data is the structured result when the tool has an output
    schema (a dict, or the unwrapped list or value), otherwise None.
    """

    server: str
    tool: str
    is_error: bool
    text: str
    data: Any = None
    duration_ms: float = 0.0

    @classmethod
    def from_mcp(cls, server: str, tool: str, raw: types.CallToolResult, duration_ms: float) -> "ToolResult":
        text = _text_of(raw)
        if raw.is_error:
            return cls(server=server, tool=tool, is_error=True, text=_error_message(tool, text), duration_ms=duration_ms)
        data = _structured_of(raw)
        if data is None and text:
            data = _json_or_none(text)
        return cls(server=server, tool=tool, is_error=False, text=text, data=data, duration_ms=duration_ms)

    def raise_for_error(self) -> "ToolResult":
        """Raise McpToolError when the tool reported a failure, else return self."""
        if self.is_error:
            raise McpToolError(self.tool, self.text)
        return self

    def parse(self, model: type[T]) -> T:
        """Validate data against a Pydantic model or a type such as list[RepositoryRow]."""
        self.raise_for_error()
        try:
            return TypeAdapter(model).validate_python(self.data)
        except ValidationError as exc:
            raise McpResponseError(f"{self.tool} returned data that does not match {model!r}: {exc.error_count()} problem(s)") from exc


def _json_or_none(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        return None
