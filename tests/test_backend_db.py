# tests of the SQLite layer (models, repository) and of the backend settings, without HTTP

import asyncio
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select, text

from ai_engine import AnswerResult, ToolExecution
from backend.config import Settings
from backend.db.models import Conversation, Message, ToolExecutionRow
from backend.db.repositories import ConversationRepository, as_history, make_title
from backend.db.session import Database


def answer(text_="an answer", tools=()):
    return AnswerResult(
        question="q", answer=text_, model="tiny:1b", rounds=1 + len(tools), prompt_tokens=10, completion_tokens=4, duration_ms=12.5,
        tool_executions=[
            ToolExecution(round=1, tool=t, arguments={"owner": "o"}, status="ok", result_text=f"result of {t}", duration_ms=3.0) for t in tools
        ],
    )


def run_db(tmp_path, scenario):
    async def go():
        db = Database(f"sqlite+aiosqlite:///{(tmp_path / 'db.sqlite').as_posix()}")
        await db.create_tables()
        try:
            return await scenario(db)
        finally:
            await db.dispose()

    return asyncio.run(go())


# ---- repository ----

def test_an_exchange_creates_the_conversation_two_messages_and_the_executions(tmp_path):
    cid = str(uuid.uuid4())

    async def scenario(db):
        async with db.session() as s:
            saved = await ConversationRepository(s).add_exchange(cid, "How many stars?", answer("Seven.", tools=("get_repository_details", "list_issues")))
        async with db.session() as s:
            return saved.id, await ConversationRepository(s).get(cid)

    message_id, conversation = run_db(tmp_path, scenario)

    assert conversation.title == "How many stars?"
    assert [(m.role, m.content) for m in conversation.messages] == [("user", "How many stars?"), ("assistant", "Seven.")]
    assistant = conversation.messages[1]
    assert assistant.id == message_id and assistant.meta["model"] == "tiny:1b" and assistant.meta["completion_tokens"] == 4
    assert [(t.position, t.tool, t.status, t.result_text) for t in assistant.tool_executions] == [
        (0, "get_repository_details", "ok", "result of get_repository_details"), (1, "list_issues", "ok", "result of list_issues"),
    ]
    assert conversation.messages[0].tool_executions == []


def test_a_second_exchange_extends_the_conversation_and_moves_updated_at(tmp_path):
    cid = str(uuid.uuid4())

    async def scenario(db):
        async with db.session() as s:
            await ConversationRepository(s).add_exchange(cid, "first", answer("a1"))
            first = (await ConversationRepository(s).get(cid)).updated_at
        await asyncio.sleep(0.01)
        async with db.session() as s:
            await ConversationRepository(s).add_exchange(cid, "second", answer("a2"))
            conversation = await ConversationRepository(s).get(cid)
        return first, conversation

    first_updated, conversation = run_db(tmp_path, scenario)

    assert [m.content for m in conversation.messages] == ["first", "a1", "second", "a2"]
    assert conversation.title == "first" and conversation.updated_at > first_updated


def test_exists_get_and_recent_messages_for_a_missing_conversation(tmp_path):
    async def scenario(db):
        async with db.session() as s:
            repo = ConversationRepository(s)
            return await repo.exists("nope"), await repo.get("nope"), await repo.recent_messages("nope", 5)

    assert run_db(tmp_path, scenario) == (False, None, [])


def test_recent_messages_are_the_last_ones_oldest_first_and_zero_means_none(tmp_path):
    cid = str(uuid.uuid4())

    async def scenario(db):
        async with db.session() as s:
            repo = ConversationRepository(s)
            for n in range(3):
                await repo.add_exchange(cid, f"q{n}", answer(f"a{n}"))
            return [m.content for m in await repo.recent_messages(cid, 3)], await repo.recent_messages(cid, 0), as_history(await repo.recent_messages(cid, 2))

    last_three, none, history = run_db(tmp_path, scenario)

    assert last_three == ["a1", "q2", "a2"] and none == []
    assert history == [{"role": "user", "content": "q2"}, {"role": "assistant", "content": "a2"}]


def test_list_is_newest_activity_first_with_counts_total_and_paging(tmp_path):
    ids = [str(uuid.uuid4()) for _ in range(3)]

    async def scenario(db):
        async with db.session() as s:
            repo = ConversationRepository(s)
            for n, cid in enumerate(ids):
                await repo.add_exchange(cid, f"q{n}", answer())
                await asyncio.sleep(0.005)
            await repo.add_exchange(ids[0], "again", answer())  # the oldest becomes the newest
            page1, total = await repo.list_conversations(2, 0)
            page2, _ = await repo.list_conversations(2, 2)
            return [(c.id, n) for c, n in page1], [(c.id, n) for c, n in page2], total

    page1, page2, total = run_db(tmp_path, scenario)

    assert page1 == [(ids[0], 4), (ids[2], 2)] and page2 == [(ids[1], 2)] and total == 3


def test_deleting_a_conversation_removes_its_messages_and_executions(tmp_path):
    cid = str(uuid.uuid4())

    async def scenario(db):
        async with db.session() as s:
            repo = ConversationRepository(s)
            await repo.add_exchange(cid, "q", answer(tools=("list_issues",)))
            gone = await repo.delete(cid)
            missing = await repo.delete(cid)
            counts = [await s.scalar(select(func.count()).select_from(t)) for t in (Conversation, Message, ToolExecutionRow)]
            return gone, missing, counts

    assert run_db(tmp_path, scenario) == (True, False, [0, 0, 0])


def test_timestamps_come_back_as_utc_aware_through_the_schema():
    from backend.schemas.chat import ConversationSummary

    naive = datetime(2026, 1, 2, 3, 4, 5)  # what SQLite gives back

    summary = ConversationSummary(id=uuid.uuid4(), title="t", created_at=naive, updated_at=naive, message_count=0)

    assert summary.created_at.tzinfo == timezone.utc and summary.model_dump(mode="json")["created_at"].endswith("Z")


def test_foreign_keys_are_enforced(tmp_path):
    async def scenario(db):
        async with db.session() as s:
            s.add(Message(conversation_id="no-such-conversation", role="user", content="x"))
            await s.commit()

    with pytest.raises(Exception, match="FOREIGN KEY"):
        run_db(tmp_path, scenario)


def test_wal_mode_and_ping(tmp_path):
    async def scenario(db):
        await db.ping()
        async with db.engine.connect() as c:
            return (await c.execute(text("PRAGMA journal_mode"))).scalar()

    assert run_db(tmp_path, scenario) == "wal"


def test_only_sqlite_is_accepted():
    with pytest.raises(ValueError, match="SQLite"):
        Database("postgresql+asyncpg://u:p@localhost/db")


def test_the_database_folder_is_created(tmp_path):
    target = tmp_path / "deep" / "er" / "app.db"

    db = Database(f"sqlite+aiosqlite:///{target.as_posix()}")
    asyncio.run(db.create_tables())
    asyncio.run(db.dispose())

    assert target.exists()


@pytest.mark.parametrize("question, expected", [
    ("short", "short"), ("  many\n\nspaces   here ", "many spaces here"), ("x" * 100, "x" * 59 + "\u2026"),
])
def test_titles_are_one_line_and_at_most_sixty_characters(question, expected):
    assert make_title(question) == expected and len(make_title(question)) <= 60


def test_a_message_with_unicode_and_quotes_is_stored_exactly(tmp_path):
    cid = str(uuid.uuid4())
    odd = "Why \u201cdoes\u201d this \u2192 fail? 'single' \"double\" ; DROP TABLE conversations; --"

    async def scenario(db):
        async with db.session() as s:
            await ConversationRepository(s).add_exchange(cid, odd, answer(odd))
            return await ConversationRepository(s).get(cid)

    conversation = run_db(tmp_path, scenario)

    assert [m.content for m in conversation.messages] == [odd, odd]


# ---- settings ----

def test_settings_defaults():
    settings = Settings()

    assert settings.cors_origins == ("http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000")
    assert (settings.chat_timeout, settings.max_message_chars, settings.max_concurrent_chats, settings.log_format) == (420, 4000, 1, "json")
    assert settings.database_url.startswith("sqlite+aiosqlite:///") and settings.database_url.endswith("data/github_intelligence.db")


def test_settings_from_environment_variables():
    settings = Settings.from_env({
        "DATABASE_URL": "sqlite+aiosqlite:///x.db", "CORS_ORIGINS": "https://app.example.com/, http://localhost:4000", "LOG_LEVEL": "debug",
        "LOG_FORMAT": "TEXT", "CHAT_TIMEOUT": "30", "MCP_CALL_TIMEOUT": "5", "MAX_MESSAGE_CHARS": "100", "MAX_CONCURRENT_CHATS": "3",
        "CONTEXT_MESSAGES": "6", "DOCS_ENABLED": "false", "HEALTH_TIMEOUT": "2", "MCP_CONNECT_TIMEOUT": "9",
    })

    assert settings.cors_origins == ("https://app.example.com", "http://localhost:4000")
    assert (settings.log_level, settings.log_format, settings.chat_timeout, settings.mcp_call_timeout) == ("DEBUG", "text", 30, 5)
    assert (settings.max_message_chars, settings.max_concurrent_chats, settings.context_messages, settings.docs_enabled) == (100, 3, 6, False)
    assert Settings.from_env({"LOG_LEVEL": " "}).log_level == "INFO"


@pytest.mark.parametrize("env", [
    {"CORS_ORIGINS": "*"}, {"CORS_ORIGINS": "localhost:5173"}, {"LOG_LEVEL": "loud"}, {"LOG_FORMAT": "xml"},
    {"CHAT_TIMEOUT": "0"}, {"CHAT_TIMEOUT": "soon"}, {"MAX_MESSAGE_CHARS": "0"}, {"MAX_CONCURRENT_CHATS": "99"},
])
def test_bad_settings_are_refused_with_a_readable_message(env):
    with pytest.raises(ValueError, match="Invalid backend setting"):
        Settings.from_env(env)
