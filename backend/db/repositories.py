"""Data access: every query on conversations lives here, services never write SQL."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ai_engine import AnswerResult
from backend.db.models import Conversation, Message, ToolExecutionRow, utcnow

TITLE_CHARS = 60


def make_title(question: str) -> str:
    one_line = " ".join(question.split())
    return one_line if len(one_line) <= TITLE_CHARS else one_line[: TITLE_CHARS - 1].rstrip() + "\u2026"


class ConversationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def exists(self, conversation_id: str) -> bool:
        found = await self._session.scalar(select(Conversation.id).where(Conversation.id == conversation_id))
        return found is not None

    async def recent_messages(self, conversation_id: str, limit: int) -> list[Message]:
        """The last `limit` messages, oldest first."""
        if limit <= 0:
            return []
        rows = await self._session.scalars(
            select(Message).where(Message.conversation_id == conversation_id).order_by(Message.id.desc()).limit(limit)
        )
        return list(reversed(rows.all()))

    async def get(self, conversation_id: str) -> Conversation | None:
        return await self._session.scalar(
            select(Conversation)
            .where(Conversation.id == conversation_id)
            .options(selectinload(Conversation.messages).selectinload(Message.tool_executions))
        )

    async def list_conversations(self, limit: int, offset: int) -> tuple[list[tuple[Conversation, int]], int]:
        """Conversations with their message count, most recently active first, and the total."""
        total = await self._session.scalar(select(func.count()).select_from(Conversation)) or 0
        counts = (
            select(Message.conversation_id, func.count(Message.id).label("n")).group_by(Message.conversation_id).subquery()
        )
        rows = await self._session.execute(
            select(Conversation, func.coalesce(counts.c.n, 0))
            .outerjoin(counts, counts.c.conversation_id == Conversation.id)
            .order_by(Conversation.updated_at.desc(), Conversation.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return [(conversation, count) for conversation, count in rows.all()], total

    async def add_exchange(self, conversation_id: str, question: str, result: AnswerResult) -> Message:
        """Save a question and its answer, creating the conversation when it is new. One transaction."""
        conversation = await self._session.get(Conversation, conversation_id)
        now = utcnow()
        if conversation is None:
            conversation = Conversation(id=conversation_id, title=make_title(question), created_at=now, updated_at=now)
            self._session.add(conversation)
        conversation.updated_at = now

        self._session.add(Message(conversation_id=conversation_id, role="user", content=question, created_at=now))
        answer = Message(
            conversation_id=conversation_id,
            role="assistant",
            content=result.answer,
            created_at=utcnow(),
            meta=_metadata(result),
            tool_executions=[
                ToolExecutionRow(
                    position=position, tool=e.tool, arguments=e.arguments, status=e.status,
                    result_text=e.result_text, duration_ms=e.duration_ms,
                )
                for position, e in enumerate(result.tool_executions)
            ],
        )
        self._session.add(answer)
        await self._session.commit()
        return answer

    async def rename(self, conversation_id: str, title: str) -> Conversation | None:
        """New title. updated_at stays, it orders the list by the last activity and a rename is none."""
        conversation = await self._session.get(Conversation, conversation_id)
        if conversation is None:
            return None
        conversation.title = title
        await self._session.commit()
        return conversation

    async def message_count(self, conversation_id: str) -> int:
        return await self._session.scalar(select(func.count(Message.id)).where(Message.conversation_id == conversation_id)) or 0

    async def delete(self, conversation_id: str) -> bool:
        conversation = await self._session.get(Conversation, conversation_id)
        if conversation is None:
            return False
        await self._session.delete(conversation)
        await self._session.commit()
        return True


def _metadata(result: AnswerResult) -> dict[str, Any]:
    return {
        "model": result.model,
        "rounds": result.rounds,
        "stopped_reason": result.stopped_reason,
        "prompt_tokens": result.prompt_tokens,
        "completion_tokens": result.completion_tokens,
        "duration_ms": result.duration_ms,
    }


def as_history(messages: Sequence[Message]) -> list[dict[str, str]]:
    """Messages in the form the AI engine takes as earlier conversation."""
    return [{"role": m.role, "content": m.content} for m in messages]
