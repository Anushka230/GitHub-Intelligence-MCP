"""Typed data of the AI engine: what the model said and what one answer contains."""

from typing import Any, Literal

from pydantic import BaseModel, Field

ToolStatus = Literal["ok", "tool_error", "invalid_arguments", "unknown_tool", "malformed", "duplicate", "skipped", "timeout"]
StopReason = Literal["answered", "max_rounds", "max_tool_calls"]


class ModelToolCall(BaseModel):
    """One tool call as the model wrote it. `problem` is set when it could not be read."""

    name: str = ""
    arguments: dict[str, Any] = Field(default_factory=dict)
    problem: str | None = None


class ModelMessage(BaseModel):
    """One reply of the model."""

    content: str = ""
    tool_calls: list[ModelToolCall] = Field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0

    def as_history_entry(self) -> dict[str, Any]:
        """The message in the form Ollama expects to get back in the next request."""
        entry: dict[str, Any] = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            entry["tool_calls"] = [
                {"function": {"name": call.name, "arguments": call.arguments}} for call in self.tool_calls
            ]
        return entry


class ToolExecution(BaseModel):
    """One tool call of one answer, kept so the caller can show or check it."""

    round: int
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    status: ToolStatus
    result_text: str = ""
    data: Any = None
    duration_ms: float = 0.0

    @property
    def ok(self) -> bool:
        return self.status == "ok"


class AnswerResult(BaseModel):
    """The answer to one question and how it came about."""

    question: str
    answer: str
    model: str
    stopped_reason: StopReason = "answered"
    rounds: int = 0
    tool_executions: list[ToolExecution] = Field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    duration_ms: float = 0.0

    @property
    def tools_used(self) -> list[str]:
        return [execution.tool for execution in self.tool_executions]
