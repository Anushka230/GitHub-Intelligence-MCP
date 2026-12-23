from typing import Literal

from pydantic import BaseModel


class HealthData(BaseModel):
    status: Literal["ok", "down"]
    version: str | None = None
    uptime_seconds: float | None = None
    detail: str | None = None


class AiHealthData(HealthData):
    model: str
    ollama_url: str
    tool_support: bool | None = None


class McpHealthData(HealthData):
    server: str
    connected: bool
    tool_count: int | None = None
