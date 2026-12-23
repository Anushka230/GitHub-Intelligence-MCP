from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _utc(value: datetime) -> datetime:
    # SQLite gives back naive datetimes, they were stored as UTC
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=100_000, description="The question. The real maximum is MAX_MESSAGE_CHARS.")
    conversation_id: UUID | None = Field(default=None, description="Continue this conversation, omit to start a new one")

    @field_validator("message")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("The message can't be empty.")
        return value


class RenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120, description="The new title, 1 to 120 characters")

    @field_validator("title")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("The title can't be empty.")
        return value


class DeletedData(BaseModel):
    deleted: bool = True
    id: UUID


class ToolExecutionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    tool: str
    arguments: dict[str, Any]
    status: str
    result_text: str
    duration_ms: float


class AnswerMetadata(BaseModel):
    model: str
    rounds: int
    stopped_reason: str
    prompt_tokens: int
    completion_tokens: int
    duration_ms: float


class ChatData(BaseModel):
    conversation_id: UUID
    message_id: int
    answer: str
    tools_used: list[str]
    tool_executions: list[ToolExecutionOut]
    metadata: AnswerMetadata


class MessageOut(BaseModel):
    id: int
    role: str
    content: str
    created_at: datetime
    tool_executions: list[ToolExecutionOut] = []
    metadata: AnswerMetadata | None = None

    @field_validator("created_at")
    @classmethod
    def _as_utc(cls, value: datetime) -> datetime:
        return _utc(value)


class ConversationSummary(BaseModel):
    id: UUID
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int

    @field_validator("created_at", "updated_at")
    @classmethod
    def _as_utc(cls, value: datetime) -> datetime:
        return _utc(value)


class ConversationDetail(ConversationSummary):
    messages: list[MessageOut]
