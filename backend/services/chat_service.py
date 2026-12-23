"""Conversations: load the context, ask the AI service, store the exchange."""

import logging
from uuid import UUID, uuid4

from backend.db.repositories import ConversationRepository, as_history
from backend.db.session import Database
from backend.errors import ApiError, not_found
from backend.schemas.chat import (
    AnswerMetadata, ChatData, ConversationDetail, ConversationSummary, MessageOut, ToolExecutionOut,
)
from backend.services.ai_service import AiService

logger = logging.getLogger("backend.chat")


class ChatService:
    def __init__(self, db: Database, ai: AiService, *, max_message_chars: int, context_messages: int) -> None:
        self._db = db
        self._ai = ai
        self._max_chars = max_message_chars
        self._context = context_messages

    async def send(self, message: str, conversation_id: UUID | None) -> ChatData:
        if len(message) > self._max_chars:
            raise ApiError(422, "message_too_long", f"The message is longer than {self._max_chars} characters.")

        conv_id = str(conversation_id) if conversation_id else str(uuid4())
        history: list[dict[str, str]] = []
        # short database sessions: nothing is held open while the model works (it can take minutes)
        async with self._db.session() as session:
            repo = ConversationRepository(session)
            if conversation_id is not None:
                if not await repo.exists(conv_id):
                    raise not_found("That conversation does not exist.", "conversation_not_found")
                history = as_history(await repo.recent_messages(conv_id, self._context))

        result = await self._ai.answer(message, history)

        async with self._db.session() as session:
            saved = await ConversationRepository(session).add_exchange(conv_id, message, result)
        logger.info("chat answered", extra={"conversation_id": conv_id})
        return ChatData(
            conversation_id=UUID(conv_id),
            message_id=saved.id,
            answer=result.answer,
            tools_used=result.tools_used,
            tool_executions=[
                ToolExecutionOut(tool=e.tool, arguments=e.arguments, status=e.status, result_text=e.result_text, duration_ms=e.duration_ms)
                for e in result.tool_executions
            ],
            metadata=AnswerMetadata(
                model=result.model, rounds=result.rounds, stopped_reason=result.stopped_reason,
                prompt_tokens=result.prompt_tokens, completion_tokens=result.completion_tokens, duration_ms=result.duration_ms,
            ),
        )

    async def history(self, limit: int, offset: int) -> tuple[list[ConversationSummary], int]:
        async with self._db.session() as session:
            rows, total = await ConversationRepository(session).list_conversations(limit, offset)
        return [
            ConversationSummary(id=UUID(c.id), title=c.title, created_at=c.created_at, updated_at=c.updated_at, message_count=count)
            for c, count in rows
        ], total

    async def rename(self, conversation_id: UUID, title: str) -> ConversationSummary:
        async with self._db.session() as session:
            repo = ConversationRepository(session)
            conversation = await repo.rename(str(conversation_id), title)
            if conversation is None:
                raise not_found("That conversation does not exist.", "conversation_not_found")
            count = await repo.message_count(str(conversation_id))
        return ConversationSummary(
            id=conversation_id, title=conversation.title, created_at=conversation.created_at,
            updated_at=conversation.updated_at, message_count=count,
        )

    async def delete(self, conversation_id: UUID) -> None:
        async with self._db.session() as session:
            if not await ConversationRepository(session).delete(str(conversation_id)):
                raise not_found("That conversation does not exist.", "conversation_not_found")
        logger.info("conversation deleted", extra={"conversation_id": str(conversation_id)})

    async def get(self, conversation_id: UUID) -> ConversationDetail:
        async with self._db.session() as session:
            conversation = await ConversationRepository(session).get(str(conversation_id))
        if conversation is None:
            raise not_found("That conversation does not exist.", "conversation_not_found")
        return ConversationDetail(
            id=conversation_id,
            title=conversation.title,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
            message_count=len(conversation.messages),
            messages=[
                MessageOut(
                    id=m.id, role=m.role, content=m.content, created_at=m.created_at,
                    tool_executions=[ToolExecutionOut.model_validate(t) for t in m.tool_executions],
                    metadata=AnswerMetadata(**m.meta) if m.meta else None,
                )
                for m in conversation.messages
            ],
        )
