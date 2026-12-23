"""Turning MCP tools into what the model sees, and cleaning what the model sends back."""

from typing import Any, Iterable

from mcp_client import ToolInfo

# this phase is read-only: a tool whose name starts with one of these verbs is never shown to the model
WRITE_VERBS = (
    "create", "update", "delete", "remove", "add", "set", "edit", "write", "push", "merge", "close", "reopen",
    "comment", "fork", "star", "unstar", "assign", "label", "lock", "unlock", "approve", "dismiss", "rename",
    "transfer", "archive", "upload", "publish", "run", "trigger", "cancel", "rerun",
)


def is_write_tool(name: str) -> bool:
    first = name.lower().split("_", 1)[0]
    return first in WRITE_VERBS


def usable_tools(tools: Iterable[ToolInfo], allowed: Iterable[str] | None = None) -> list[ToolInfo]:
    """The tools the model may use: no write tools, and only `allowed` ones when that is given."""
    allowed_set = None if allowed is None else set(allowed)
    return [t for t in tools if not is_write_tool(t.name) and (allowed_set is None or t.name in allowed_set)]


def to_ollama_tools(tools: Iterable[ToolInfo]) -> list[dict[str, Any]]:
    """Ollama wants the same information the MCP server gives, wrapped differently."""
    return [
        {
            "type": "function",
            "function": {"name": t.name, "description": t.description or "", "parameters": t.input_schema},
        }
        for t in tools
    ]


def clean_args(args: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    """Keep only the arguments the tool has and drop empty ones.

    The 3B model likes to add made-up arguments (stars=None and so on). The server still checks
    everything that is left, this only removes the noise.
    """
    allowed = schema.get("properties", {})
    return {k: v for k, v in args.items() if k in allowed and v is not None}


def shorten(text: str, limit: int) -> str:
    """Cut a long tool result so it does not fill the small context window of a local model."""
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n[cut: {len(text) - limit} more characters were not shown]"
