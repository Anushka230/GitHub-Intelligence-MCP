"""Settings of the AI engine, read from environment variables."""

import os
from urllib.parse import urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

DEFAULT_OLLAMA_URL = "http://localhost:11434"
DEFAULT_MODEL = "llama3.2:3b"


def normalize_base_url(url: str) -> str:
    """Accept the base address, or the older full chat address (.../api/chat), and return the base."""
    parts = urlsplit(url.strip())
    path = parts.path.rstrip("/")
    if path.endswith("/api/chat"):
        path = path[: -len("/api/chat")]
    return urlunsplit((parts.scheme, parts.netloc, path, "", "")).rstrip("/")


class AiConfig(BaseModel):
    """How to reach the model and how far the engine may go on one question."""

    model_config = ConfigDict(frozen=True)

    ollama_url: str = DEFAULT_OLLAMA_URL
    model: str = Field(default=DEFAULT_MODEL, min_length=1)
    timeout: float = Field(default=300.0, gt=0, description="seconds for one request to Ollama, a CPU-only model is slow")
    retries: int = Field(default=2, ge=0, le=10, description="extra tries after a connection error or a 5xx answer")
    retry_delay: float = Field(default=1.0, ge=0, description="seconds before the first retry, doubled every time")
    temperature: float = Field(default=0.0, ge=0, le=2, description="0 keeps the answers as close to the tool data as possible")
    num_ctx: int | None = Field(default=None, ge=512, description="context window in tokens, None keeps the model default")
    keep_alive: str | None = Field(default=None, description="how long Ollama keeps the model loaded, for example 10m")
    max_rounds: int = Field(default=5, ge=1, le=50, description="most model requests for one question")
    max_tool_calls: int = Field(default=10, ge=1, le=100, description="most tool calls for one question")
    max_history_messages: int = Field(default=40, ge=4, description="messages kept between questions, not counting the system prompt")
    max_tool_chars: int = Field(default=8000, ge=200, description="a longer tool result is cut before the model sees it")

    @field_validator("ollama_url")
    @classmethod
    def _clean_url(cls, value: str) -> str:
        cleaned = normalize_base_url(value)
        if not cleaned.startswith(("http://", "https://")) or not urlsplit(cleaned).netloc:
            raise ValueError("must be an http:// or https:// address")
        return cleaned

    @classmethod
    def from_env(cls, env: "os._Environ[str] | dict[str, str] | None" = None) -> "AiConfig":
        """Read OLLAMA_URL, OLLAMA_MODEL, OLLAMA_TIMEOUT, OLLAMA_RETRIES, OLLAMA_TEMPERATURE,
        OLLAMA_NUM_CTX, OLLAMA_KEEP_ALIVE, AI_MAX_ROUNDS, AI_MAX_TOOL_CALLS, AI_MAX_HISTORY and
        AI_MAX_TOOL_CHARS. Missing or empty variables keep the default, a bad value raises ValueError."""
        source = os.environ if env is None else env
        names = {
            "ollama_url": "OLLAMA_URL",
            "model": "OLLAMA_MODEL",
            "timeout": "OLLAMA_TIMEOUT",
            "retries": "OLLAMA_RETRIES",
            "temperature": "OLLAMA_TEMPERATURE",
            "num_ctx": "OLLAMA_NUM_CTX",
            "keep_alive": "OLLAMA_KEEP_ALIVE",
            "max_rounds": "AI_MAX_ROUNDS",
            "max_tool_calls": "AI_MAX_TOOL_CALLS",
            "max_history_messages": "AI_MAX_HISTORY",
            "max_tool_chars": "AI_MAX_TOOL_CHARS",
        }
        values = {field: source[name].strip() for field, name in names.items() if source.get(name, "").strip()}
        try:
            return cls(**values)
        except ValueError as problem:
            raise ValueError(f"Invalid AI engine setting: {problem}") from problem
