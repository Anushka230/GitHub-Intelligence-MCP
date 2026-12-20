"""Connects a language model (Ollama) to MCP tools. Used by chat.py and by the API."""

from orchestration.agent import GAVE_UP_TEXT, MAX_ROUNDS, ChatTurn, ToolCallRecord, answer, run_turn
from orchestration.ollama import MODEL, OLLAMA_URL, OllamaError, ask_ollama, error_text
from orchestration.prompts import EMPTY_RESULT_TEXT, SYSTEM_PROMPT
from orchestration.tools import clean_args, to_ollama_tools

__all__ = [
    "EMPTY_RESULT_TEXT",
    "GAVE_UP_TEXT",
    "MAX_ROUNDS",
    "MODEL",
    "OLLAMA_URL",
    "SYSTEM_PROMPT",
    "ChatTurn",
    "OllamaError",
    "ToolCallRecord",
    "answer",
    "ask_ollama",
    "clean_args",
    "error_text",
    "run_turn",
    "to_ollama_tools",
]
