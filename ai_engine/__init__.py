"""Local AI engine: an Ollama model that picks and runs MCP tools and answers from their results."""

from ai_engine.config import AiConfig
from ai_engine.engine import AiEngine
from ai_engine.errors import (
    AiEngineError,
    ModelToolSupportError,
    OllamaConnectionError,
    OllamaModelNotFoundError,
    OllamaResponseError,
    OllamaTimeoutError,
)
from ai_engine.models import AnswerResult, ModelMessage, ModelToolCall, ToolExecution
from ai_engine.ollama import OllamaService
from ai_engine.prompts import EMPTY_RESULT_TEXT, SYSTEM_PROMPT
from ai_engine.tools import clean_args, to_ollama_tools

__all__ = [
    "AiConfig", "AiEngine", "AiEngineError", "AnswerResult", "EMPTY_RESULT_TEXT", "ModelMessage",
    "ModelToolCall", "ModelToolSupportError", "OllamaConnectionError", "OllamaModelNotFoundError",
    "OllamaResponseError", "OllamaService", "OllamaTimeoutError", "SYSTEM_PROMPT", "ToolExecution",
    "clean_args", "to_ollama_tools",
]
