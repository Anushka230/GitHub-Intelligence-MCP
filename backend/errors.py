"""One error type for the API and the translation of every internal failure into it.

Nothing here puts a traceback or an unknown exception message into a response.
"""

import asyncio
from typing import Any

from ai_engine import (
    AiEngineError,
    ModelToolSupportError,
    OllamaConnectionError,
    OllamaModelNotFoundError,
    OllamaResponseError,
    OllamaTimeoutError,
)
from mcp_client import (
    McpClientError,
    McpConnectionError,
    McpInvalidArgumentsError,
    McpNotConnectedError,
    McpTimeoutError,
    McpToolNotFoundError,
)


class ApiError(Exception):
    """An error with the HTTP status and the stable code the client sees."""

    def __init__(
        self, status_code: int, code: str, message: str, details: Any = None, headers: dict[str, str] | None = None
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers or {}


def not_found(message: str, code: str = "not_found") -> ApiError:
    return ApiError(404, code, message)


def map_tool_error(text: str) -> ApiError:
    """Turn the message of a failed GitHub tool into an HTTP error.

    The messages are written by github_client for the model and contain no secrets. The
    wording decides the status: a missing repository is 404, a limit is 429, a bad value 422.
    """
    lowered = text.lower()
    if "was not found" in lowered or "could not find" in lowered:
        return ApiError(404, "github_not_found", text)
    if "rate limit" in lowered:
        return ApiError(429, "github_rate_limited", text)
    if "rejected the token" in lowered:
        return ApiError(502, "github_auth_failed", "GitHub rejected the token the backend uses.")
    if "needs a github_token" in lowered:
        return ApiError(503, "github_token_missing", "This request needs a GitHub token, which the backend does not have.")
    if "could not reach github" in lowered or "did not finish" in lowered or "unexpected status" in lowered:
        return ApiError(502, "github_unavailable", text)
    if "refused the request (403)" in lowered:
        return ApiError(403, "github_forbidden", text)
    if "is empty (it has no commits)" in lowered:
        return ApiError(404, "github_empty_repository", text)
    return ApiError(422, "invalid_request", text)


def translate(exc: BaseException) -> ApiError | None:
    """The ApiError for a known internal exception, None for anything unknown."""
    if isinstance(exc, ApiError):
        return exc
    # model problems
    if isinstance(exc, OllamaConnectionError):
        return ApiError(503, "ai_unavailable", "The local AI model (Ollama) is not reachable.")
    if isinstance(exc, OllamaTimeoutError):
        return ApiError(504, "ai_timeout", "The AI model took too long to answer.")
    if isinstance(exc, OllamaModelNotFoundError):
        return ApiError(503, "ai_model_missing", "The configured AI model is not installed in Ollama.")
    if isinstance(exc, ModelToolSupportError):
        return ApiError(503, "ai_model_unsupported", "The configured AI model cannot call tools.")
    if isinstance(exc, OllamaResponseError):
        return ApiError(502, "ai_bad_response", "The AI model returned an error or an unreadable answer.")
    if isinstance(exc, AiEngineError):
        return ApiError(502, "ai_error", "The AI engine failed.")
    # MCP problems
    if isinstance(exc, McpToolNotFoundError):
        return ApiError(404, "tool_not_found", str(exc))
    if isinstance(exc, McpInvalidArgumentsError):
        return ApiError(422, "invalid_tool_arguments", str(exc))
    if isinstance(exc, McpTimeoutError):
        return ApiError(504, "mcp_timeout", "The tool did not finish in time.")
    if isinstance(exc, (McpConnectionError, McpNotConnectedError)):
        return ApiError(503, "mcp_unavailable", "The MCP server is not available.")
    if isinstance(exc, McpClientError):
        return ApiError(502, "mcp_error", "The MCP server sent an unexpected answer.")
    # asyncio.TimeoutError is a different class from TimeoutError before Python 3.11
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return ApiError(504, "timeout", "The request took too long.")
    return None
