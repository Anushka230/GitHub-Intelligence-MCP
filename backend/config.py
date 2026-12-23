"""Settings of the backend, read from environment variables."""

import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATABASE_URL = f"sqlite+aiosqlite:///{(PROJECT_ROOT / 'data' / 'github_intelligence.db').as_posix()}"
DEFAULT_CORS_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000")


class Settings(BaseModel):
    """Everything configurable. Secrets (the GitHub token) are not here: they stay in the
    environment of the MCP server process and never pass through the API."""

    model_config = ConfigDict(frozen=True)

    database_url: str = DEFAULT_DATABASE_URL
    cors_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS
    log_level: str = "INFO"
    log_format: str = Field(default="json", description="json or text")
    chat_timeout: float = Field(default=420.0, gt=0, description="seconds for one chat answer, a CPU model is slow")
    mcp_connect_timeout: float = Field(default=30.0, gt=0)
    mcp_call_timeout: float = Field(default=60.0, gt=0, description="seconds for one MCP tool call")
    health_timeout: float = Field(default=10.0, gt=0)
    max_message_chars: int = Field(default=4000, ge=1, le=100_000)
    max_concurrent_chats: int = Field(default=1, ge=1, le=16, description="questions answered at the same time")
    context_messages: int = Field(default=20, ge=0, le=200, description="earlier messages given to the model")
    docs_enabled: bool = True

    @field_validator("log_level")
    @classmethod
    def _level(cls, value: str) -> str:
        value = value.upper()
        if value not in ("DEBUG", "INFO", "WARNING", "ERROR"):
            raise ValueError("must be DEBUG, INFO, WARNING or ERROR")
        return value

    @field_validator("log_format")
    @classmethod
    def _format(cls, value: str) -> str:
        value = value.lower()
        if value not in ("json", "text"):
            raise ValueError("must be json or text")
        return value

    @field_validator("cors_origins")
    @classmethod
    def _origins(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for origin in value:
            if origin != "*" and not origin.startswith(("http://", "https://")):
                raise ValueError(f"'{origin}' is not an http:// or https:// origin")
        if "*" in value:
            raise ValueError("'*' is not allowed, list the frontend origins")
        return value

    @classmethod
    def from_env(cls, env: "dict[str, str] | os._Environ[str] | None" = None) -> "Settings":
        """DATABASE_URL, CORS_ORIGINS (comma separated), LOG_LEVEL, LOG_FORMAT, CHAT_TIMEOUT,
        MCP_CONNECT_TIMEOUT, MCP_CALL_TIMEOUT, HEALTH_TIMEOUT, MAX_MESSAGE_CHARS,
        MAX_CONCURRENT_CHATS, CONTEXT_MESSAGES, DOCS_ENABLED. Empty variables keep the default."""
        source = os.environ if env is None else env
        names = {
            "database_url": "DATABASE_URL", "log_level": "LOG_LEVEL", "log_format": "LOG_FORMAT",
            "chat_timeout": "CHAT_TIMEOUT", "mcp_connect_timeout": "MCP_CONNECT_TIMEOUT",
            "mcp_call_timeout": "MCP_CALL_TIMEOUT", "health_timeout": "HEALTH_TIMEOUT",
            "max_message_chars": "MAX_MESSAGE_CHARS", "max_concurrent_chats": "MAX_CONCURRENT_CHATS",
            "context_messages": "CONTEXT_MESSAGES", "docs_enabled": "DOCS_ENABLED",
        }
        values: dict[str, object] = {f: source[n].strip() for f, n in names.items() if source.get(n, "").strip()}
        origins = source.get("CORS_ORIGINS", "").strip()
        if origins:
            values["cors_origins"] = tuple(o.strip().rstrip("/") for o in origins.split(",") if o.strip())
        try:
            return cls(**values)
        except ValueError as problem:
            raise ValueError(f"Invalid backend setting: {problem}") from problem
