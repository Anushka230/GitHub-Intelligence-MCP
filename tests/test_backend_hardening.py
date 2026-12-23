# authentication, rate limiting, migrations, rename/delete of conversations and the global request timeout

import asyncio
import sqlite3
import time
import uuid

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from backend.config import Settings
from backend.db.base import Base
from backend.db.session import Database
from backend.ratelimit import SlidingWindowLimiter
from backend_helpers import API, FlakyMcpClient, backend
from test_backend_api import assert_envelope_error, assert_envelope_ok

KEY = "k" * 32
AUTH = {"Authorization": f"Bearer {KEY}"}


# ---- settings ----

def test_a_short_api_key_is_refused_and_a_blank_one_means_no_auth():
    with pytest.raises(ValueError, match="16 characters"):
        Settings(api_key="short")
    assert Settings(api_key="   ").api_key is None
    assert Settings.from_env({"API_KEY": KEY}).api_key == KEY
    assert KEY not in repr(Settings(api_key=KEY))  # never in a log line


def test_new_settings_come_from_the_environment_and_are_validated():
    s = Settings.from_env({"REQUEST_TIMEOUT": "5", "RATE_LIMIT_PER_MINUTE": "7", "CHAT_RATE_LIMIT_PER_MINUTE": "0", "TRUST_PROXY": "true"})
    assert (s.request_timeout, s.rate_limit_per_minute, s.chat_rate_limit_per_minute, s.trust_proxy) == (5, 7, 0, True)
    with pytest.raises(ValueError):
        Settings(request_timeout=0)
    with pytest.raises(ValueError):
        Settings(rate_limit_per_minute=-1)


# ---- the limiter itself ----

def test_the_window_slides_and_a_refused_hit_is_not_counted():
    now = [0.0]
    limiter = SlidingWindowLimiter(2, 60, clock=lambda: now[0])
    assert limiter.hit("a") is None
    now[0] = 10
    assert limiter.hit("a") is None
    now[0] = 20
    assert limiter.hit("a") == pytest.approx(40)  # the first hit leaves the window at t=60
    now[0] = 30
    assert limiter.hit("a") == pytest.approx(30)  # still the first hit, so the refusals did not extend it
    assert limiter.hit("b") is None  # another client has its own window
    now[0] = 60.1
    assert limiter.hit("a") is None


def test_limit_zero_switches_it_off_and_old_keys_are_forgotten():
    off = SlidingWindowLimiter(0)
    assert not off.enabled and all(off.hit("a") is None for _ in range(100))
    now = [0.0]
    limiter = SlidingWindowLimiter(5, 10, clock=lambda: now[0], max_keys=3)
    for i in range(4):
        limiter.hit(f"k{i}")
    now[0] = 100
    limiter.hit("fresh")
    assert list(limiter._hits) == ["fresh"]


# ---- authentication ----

def test_without_an_api_key_set_everything_is_open():
    with backend() as (client, _):
        assert_envelope_ok(client.get(f"{API}/chat/history"))
        status = assert_envelope_ok(client.get(f"{API}/auth/status"))["data"]
    assert status == {"auth_required": False, "authenticated": True}


@pytest.mark.parametrize("path", ["/chat/history", "/repositories", "/mcp/tools", "/health/ai", "/health/mcp"])
def test_protected_routes_need_the_key(path):
    with backend(api_key=KEY) as (client, _):
        error = assert_envelope_error(client.get(f"{API}{path}"), 401, "unauthorized")
        assert client.get(f"{API}{path}").headers["WWW-Authenticate"] == "Bearer"
        assert "key" in error["message"]
        assert_envelope_error(client.get(f"{API}{path}", headers={"Authorization": "Bearer " + "x" * 32}), 401, "unauthorized")
        assert client.get(f"{API}{path}", headers=AUTH).status_code != 401


def test_the_write_routes_are_protected_too():
    with backend(api_key=KEY) as (client, _):
        cid = uuid.uuid4()
        assert_envelope_error(client.post(f"{API}/chat", json={"message": "hi"}), 401, "unauthorized")
        assert_envelope_error(client.delete(f"{API}/chat/{cid}"), 401, "unauthorized")
        assert_envelope_error(client.patch(f"{API}/chat/{cid}", json={"title": "x"}), 401, "unauthorized")
        assert_envelope_error(client.post(f"{API}/mcp/tools/x/execute", json={}), 401, "unauthorized")
        assert client.ollama.chats == []  # nothing reached the model


def test_the_liveness_check_and_auth_status_stay_open():
    with backend(api_key=KEY) as (client, _):
        assert_envelope_ok(client.get(f"{API}/health"))
        assert client.get(f"{API}/auth/status").json()["data"] == {"auth_required": True, "authenticated": False}
        wrong = client.get(f"{API}/auth/status", headers={"Authorization": "Bearer " + "z" * 32}).json()["data"]
        right = client.get(f"{API}/auth/status", headers=AUTH).json()["data"]
    assert wrong == {"auth_required": True, "authenticated": False}
    assert right == {"auth_required": True, "authenticated": True}


def test_other_authorization_schemes_do_not_pass():
    with backend(api_key=KEY) as (client, _):
        for header in (KEY, f"Basic {KEY}", f"bearer{KEY}"):
            assert client.get(f"{API}/chat/history", headers={"Authorization": header}).status_code == 401
        assert client.get(f"{API}/chat/history", headers={"Authorization": f"bearer {KEY}"}).status_code == 200  # the scheme is case-insensitive


def test_the_key_never_appears_in_a_response_or_the_openapi_document():
    with backend(api_key=KEY) as (client, _):
        texts = [client.get(f"{API}/chat/history").text, client.get("/openapi.json").text, client.get(f"{API}/auth/status").text]
        scheme = client.get("/openapi.json").json()["components"]["securitySchemes"]
    assert all(KEY not in t for t in texts)
    assert any(s.get("scheme") == "bearer" for s in scheme.values())  # Swagger UI shows its Authorize button


def test_guessing_the_key_gets_a_client_blocked_even_for_the_right_key():
    with backend(api_key=KEY, auth_fail_limit_per_minute=3) as (client, _):
        for i in range(3):
            assert client.get(f"{API}/chat/history", headers={"Authorization": f"Bearer {'g' * 20}{i}"}).status_code == 401
        blocked = client.get(f"{API}/chat/history", headers=AUTH)
        assert_envelope_error(blocked, 429, "too_many_failed_attempts")
        assert int(blocked.headers["Retry-After"]) >= 1
        assert_envelope_error(client.get(f"{API}/auth/status", headers=AUTH), 429, "too_many_failed_attempts")
        assert client.get(f"{API}/health").status_code == 200  # liveness is never blocked


def test_missing_keys_are_not_counted_as_guesses():
    with backend(api_key=KEY, auth_fail_limit_per_minute=2) as (client, _):
        for _ in range(5):
            assert client.get(f"{API}/chat/history").status_code == 401
        assert client.get(f"{API}/chat/history", headers=AUTH).status_code == 200


def test_cors_preflight_allows_the_authorization_header_and_the_new_methods():
    with backend(api_key=KEY, cors_origins=("http://localhost:5173",)) as (client, _):
        reply = client.options(
            f"{API}/chat/{uuid.uuid4()}",
            headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "DELETE", "Access-Control-Request-Headers": "authorization"},
        )
        patch = client.options(
            f"{API}/chat/{uuid.uuid4()}", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "PATCH"}
        )
    assert reply.status_code == 200 and "authorization" in reply.headers["access-control-allow-headers"].lower()
    assert patch.status_code == 200


def test_a_401_still_carries_the_cors_headers_so_the_browser_can_read_it():
    with backend(api_key=KEY, cors_origins=("http://localhost:5173",)) as (client, _):
        reply = client.get(f"{API}/chat/history", headers={"Origin": "http://localhost:5173"})
    assert reply.status_code == 401 and reply.headers["access-control-allow-origin"] == "http://localhost:5173"


# ---- rate limiting ----

def test_the_general_limit_gives_429_with_retry_after_then_recovers_per_client():
    with backend(rate_limit_per_minute=3) as (client, _):
        assert [client.get(f"{API}/chat/history").status_code for _ in range(3)] == [200, 200, 200]
        limited = client.get(f"{API}/chat/history")
        assert_envelope_error(limited, 429, "rate_limited")
        assert 1 <= int(limited.headers["Retry-After"]) <= 60
        assert client.get(f"{API}/health").status_code == 200  # exempt


def test_a_refused_request_is_not_executed():
    with backend(chat_rate_limit_per_minute=1) as (client, ollama):
        assert client.post(f"{API}/chat", json={"message": "one"}).status_code == 200
        calls = len(ollama.chats)
        assert_envelope_error(client.post(f"{API}/chat", json={"message": "two"}), 429, "rate_limited")
        assert len(ollama.chats) == calls


def test_the_chat_limit_is_separate_from_the_general_one():
    with backend(chat_rate_limit_per_minute=1, rate_limit_per_minute=50) as (client, _):
        assert client.post(f"{API}/chat", json={"message": "one"}).status_code == 200
        assert client.post(f"{API}/chat", json={"message": "two"}).status_code == 429
        assert client.get(f"{API}/chat/history").status_code == 200


def test_zero_means_unlimited():
    with backend(rate_limit_per_minute=0, chat_rate_limit_per_minute=0) as (client, _):
        assert all(client.get(f"{API}/chat/history").status_code == 200 for _ in range(30))


def test_clients_behind_a_trusted_proxy_are_told_apart_by_the_forwarded_address():
    with backend(rate_limit_per_minute=1, trust_proxy=True) as (client, _):
        one = {"X-Forwarded-For": "spoofed, 10.0.0.1"}
        other = {"X-Forwarded-For": "10.0.0.2"}
        assert client.get(f"{API}/chat/history", headers=one).status_code == 200
        assert client.get(f"{API}/chat/history", headers=one).status_code == 429
        assert client.get(f"{API}/chat/history", headers=other).status_code == 200


def test_without_a_trusted_proxy_the_forwarded_header_cannot_be_used_to_dodge_the_limit():
    with backend(rate_limit_per_minute=1) as (client, _):
        assert client.get(f"{API}/chat/history", headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 200
        assert client.get(f"{API}/chat/history", headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 429


# ---- rename and delete ----

def ask(client, text="How many issues?"):
    return client.post(f"{API}/chat", json={"message": text}).json()["data"]["conversation_id"]


def test_rename_changes_the_title_and_keeps_the_order_and_messages():
    with backend() as (client, _):
        first = ask(client, "first")
        second = ask(client, "second")
        before = client.get(f"{API}/chat/history").json()["data"]
        reply = client.patch(f"{API}/chat/{first}", json={"title": "  My   renamed\n chat "})
        data = assert_envelope_ok(reply)["data"]
        after = client.get(f"{API}/chat/history").json()["data"]
        detail = client.get(f"{API}/chat/{first}").json()["data"]

    assert [c["id"] for c in before] == [second, first]
    assert data["title"] == "My renamed chat" and data["id"] == first and data["message_count"] == 2
    assert [c["id"] for c in after] == [second, first] and after[1]["title"] == "My renamed chat"
    assert after[1]["updated_at"] == before[1]["updated_at"]
    assert len(detail["messages"]) == 2 and detail["title"] == "My renamed chat"


@pytest.mark.parametrize("body", [{"title": ""}, {"title": "   "}, {"title": "x" * 121}, {}, {"title": 5}, {"name": "x"}])
def test_rename_rejects_bad_titles(body):
    with backend() as (client, _):
        cid = ask(client)
        assert_envelope_error(client.patch(f"{API}/chat/{cid}", json=body), 422, "validation_error")
        assert client.get(f"{API}/chat/{cid}").json()["data"]["title"] == "How many issues?"


def test_rename_accepts_the_longest_title():
    with backend() as (client, _):
        cid = ask(client)
        assert client.patch(f"{API}/chat/{cid}", json={"title": "x" * 120}).json()["data"]["title"] == "x" * 120


def test_rename_and_delete_of_an_unknown_or_malformed_id():
    with backend() as (client, _):
        missing = uuid.uuid4()
        assert_envelope_error(client.patch(f"{API}/chat/{missing}", json={"title": "x"}), 404, "conversation_not_found")
        assert_envelope_error(client.delete(f"{API}/chat/{missing}"), 404, "conversation_not_found")
        assert_envelope_error(client.delete(f"{API}/chat/not-a-uuid"), 422, "validation_error")
        assert_envelope_error(client.patch("/api/v1/chat/not-a-uuid", json={"title": "x"}), 422, "validation_error")


def test_delete_removes_the_conversation_its_messages_and_tool_executions(tmp_path):
    with backend() as (client, _):
        keep = ask(client, "keep me")
        gone = ask(client, "delete me")
        reply = client.delete(f"{API}/chat/{gone}")
        data = assert_envelope_ok(reply)["data"]
        assert data == {"deleted": True, "id": gone}
        assert_envelope_error(client.get(f"{API}/chat/{gone}"), 404, "conversation_not_found")
        assert_envelope_error(client.delete(f"{API}/chat/{gone}"), 404, "conversation_not_found")  # not idempotent on purpose
        listing = client.get(f"{API}/chat/history").json()
        assert [c["id"] for c in listing["data"]] == [keep] and listing["meta"]["total"] == 1
        assert client.get(f"{API}/chat/{keep}").json()["data"]["message_count"] == 2
        assert_envelope_error(client.post(f"{API}/chat", json={"message": "again", "conversation_id": gone}), 404, "conversation_not_found")
        db = sqlite3.connect(f"{client.directory}/test.db")
        counts = [db.execute(f"select count(*) from {t}").fetchone()[0] for t in ("conversations", "messages", "tool_executions")]
        db.close()
    assert counts[0] == 1 and counts[1] == 2  # nothing of the deleted one is left behind


# ---- migrations ----

def sync_url(path):
    return f"sqlite:///{path.as_posix()}"


def migrate(path):
    async def go():
        db = Database(f"sqlite+aiosqlite:///{path.as_posix()}")
        try:
            await db.migrate()
            await db.migrate()  # running it again changes nothing
        finally:
            await db.dispose()

    asyncio.run(go())


def test_a_new_database_is_created_by_the_migration_and_versioned(tmp_path):
    path = tmp_path / "new.db"
    migrate(path)
    engine = create_engine(sync_url(path))
    names = set(inspect(engine).get_table_names())
    version = engine.connect().exec_driver_sql("select version_num from alembic_version").scalar()
    engine.dispose()
    assert {"conversations", "messages", "tool_executions", "alembic_version"} <= names and version == "0001"


def test_a_database_made_by_create_all_keeps_its_data_and_gets_versioned(tmp_path):
    path = tmp_path / "old.db"

    async def old():
        db = Database(f"sqlite+aiosqlite:///{path.as_posix()}")
        await db.create_tables()
        await db.dispose()

    asyncio.run(old())
    raw = sqlite3.connect(path)
    raw.execute("insert into conversations values ('c1', 'Old chat', '2026-01-01 00:00:00', '2026-01-01 00:00:00')")
    raw.commit()
    raw.close()

    migrate(path)

    raw = sqlite3.connect(path)
    assert raw.execute("select title from conversations").fetchall() == [("Old chat",)]
    assert raw.execute("select version_num from alembic_version").fetchall() == [("0001",)]
    raw.close()


def test_the_migrations_and_the_models_describe_the_same_schema(tmp_path):
    """If a model changes without a new migration this fails: run `alembic revision --autogenerate`."""
    path = tmp_path / "drift.db"
    migrate(path)
    engine = create_engine(sync_url(path))
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection, opts={"compare_type": True}), Base.metadata)
    engine.dispose()
    assert diff == []


def test_the_migration_can_be_undone(tmp_path):
    from alembic import command

    from backend.db.session import alembic_config

    path = tmp_path / "down.db"
    migrate(path)
    engine = create_engine(sync_url(path))
    config = alembic_config()
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, "base")
    assert set(inspect(engine).get_table_names()) == {"alembic_version"}
    engine.dispose()


def test_the_backend_migrates_at_startup(tmp_path):
    with backend(directory=str(tmp_path)) as (client, _):
        assert client.get(f"{API}/health").status_code == 200
    raw = sqlite3.connect(tmp_path / "test.db")
    assert raw.execute("select version_num from alembic_version").fetchall() == [("0001",)]
    raw.close()


# ---- request timeout ----

class SlowClient(FlakyMcpClient):
    async def list_tools(self, *, refresh=False):
        if getattr(self, "slow", False):
            await asyncio.sleep(5)
        return await super().list_tools(refresh=refresh)


def test_a_request_that_takes_too_long_ends_with_504():
    clients = []

    def factory():
        clients.append(SlowClient())
        return clients[-1]

    with backend(factory=factory, request_timeout=0.4, mcp_call_timeout=30, health_timeout=30) as (client, _):
        for c in clients:
            c.slow = True
        started = time.monotonic()
        reply = client.get(f"{API}/mcp/tools")
        took = time.monotonic() - started
        error = assert_envelope_error(reply, 504, "request_timeout")
        assert took < 3 and "too long" in error["message"]
        assert client.get(f"{API}/health").status_code == 200  # the server carries on


def test_a_chat_question_gets_the_chat_timeout_not_the_short_one():
    from backend.main import TimeoutMiddleware

    middleware = TimeoutMiddleware(None, Settings(request_timeout=5, chat_timeout=100))
    assert middleware.limit({"method": "POST", "path": "/api/v1/chat"}) == 120
    assert middleware.limit({"method": "POST", "path": "/api/v1/chat/"}) == 120
    assert middleware.limit({"method": "GET", "path": "/api/v1/chat"}) == 5
    assert middleware.limit({"method": "GET", "path": "/api/v1/chat/history"}) == 5
    assert middleware.limit({"method": "PATCH", "path": "/api/v1/chat/abc"}) == 5
