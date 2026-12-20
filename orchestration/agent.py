"""One question to the model, with as many tool calls as it needs.

Knows nothing about the command line or a web framework: the caller passes an
MCP client (McpClient) and an Ollama-style tool list, and gets a ChatTurn back.
"""

from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel, Field

from mcp_client import McpInvalidArgumentsError, McpToolNotFoundError
from orchestration.ollama import OllamaError, ask_ollama
from orchestration.prompts import EMPTY_RESULT_TEXT
from orchestration.tools import clean_args

MAX_ROUNDS = 5  # stop if the model keeps calling tools forever
GAVE_UP_TEXT = "I called too many tools without getting an answer."


class ToolCaller(Protocol):
    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any: ...


class ToolCallRecord(BaseModel):
    """One tool the model called. is_error: the tool failed, or the model made a mistake."""

    name: str
    arguments: dict[str, Any]
    is_error: bool = False


class ChatTurn(BaseModel):
    answer: str
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)


OnToolCall = Callable[[str, dict[str, Any]], None]


async def run_turn(
    question: str,
    http,
    client: ToolCaller,
    tools: list[dict],
    history: list[dict],
    on_tool_call: OnToolCall | None = None,
) -> ChatTurn:
    """Ask the model, run the tools it asks for, until it answers.

    history is changed in place, so the next question sees this one. When Ollama fails the
    question is removed from it again and OllamaError is raised. on_tool_call(name, arguments)
    is called before each tool runs, for progress output.
    """
    schemas = {t["function"]["name"]: t["function"]["parameters"] for t in tools}
    start = len(history)
    history.append({"role": "user", "content": question})
    records: list[ToolCallRecord] = []

    for _ in range(MAX_ROUNDS):
        try:
            message = await ask_ollama(http, history, tools)
        except OllamaError:
            # forget this question, so the next one starts from a clean history
            del history[start:]
            raise
        history.append(message)

        calls = message.get("tool_calls")
        if not calls:
            return ChatTurn(answer=message.get("content", ""), tool_calls=records)

        for call in calls:
            name = call["function"]["name"]
            args = clean_args(call["function"]["arguments"], schemas.get(name, {}))
            if on_tool_call is not None:
                on_tool_call(name, args)
            text, failed = await _run_tool(client, name, args)
            records.append(ToolCallRecord(name=name, arguments=args, is_error=failed))
            history.append({"role": "tool", "tool_name": name, "content": text})

    return ChatTurn(answer=GAVE_UP_TEXT, tool_calls=records)


async def answer(question: str, http, client: ToolCaller, tools: list[dict], history: list[dict]) -> str:
    """run_turn, when only the text is wanted."""
    return (await run_turn(question, http, client, tools, history)).answer


async def _run_tool(client: ToolCaller, name: str, args: dict[str, Any]) -> tuple[str, bool]:
    try:
        result = await client.call_tool(name, args)
    except (McpInvalidArgumentsError, McpToolNotFoundError) as mistake:
        # the model made the mistake, so it gets the message and can try again
        return str(mistake), True
    return result.text or EMPTY_RESULT_TEXT, bool(getattr(result, "is_error", False))
