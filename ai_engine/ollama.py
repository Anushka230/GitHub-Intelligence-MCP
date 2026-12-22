"""Connection to Ollama: one chat request with retries, a model check, and a strict reader of the reply."""

import asyncio
import json
import logging
from typing import Any

import httpx

from ai_engine.config import AiConfig
from ai_engine.errors import (
    ModelToolSupportError,
    OllamaConnectionError,
    OllamaModelNotFoundError,
    OllamaResponseError,
    OllamaTimeoutError,
)
from ai_engine.models import ModelMessage, ModelToolCall

logger = logging.getLogger("ai_engine.ollama")


def parse_message(body: Any) -> ModelMessage:
    """Turn the JSON of /api/chat into a ModelMessage.

    A reply without a message raises OllamaResponseError. A tool call that cannot be read is kept with
    `problem` set, so the engine can tell the model what was wrong instead of stopping.
    """
    message = body.get("message") if isinstance(body, dict) else None
    if not isinstance(message, dict):
        raise OllamaResponseError("Ollama sent a reply without a message.")
    content = message.get("content")
    if content is None:
        content = ""
    if not isinstance(content, str):
        raise OllamaResponseError("Ollama sent a message whose content is not text.")

    raw_calls = message.get("tool_calls") or []
    if not isinstance(raw_calls, list):
        raise OllamaResponseError("Ollama sent tool calls in an unexpected form.")
    return ModelMessage(
        content=content,
        tool_calls=[_parse_call(raw) for raw in raw_calls],
        prompt_tokens=_count(body.get("prompt_eval_count")),
        completion_tokens=_count(body.get("eval_count")),
    )


def _count(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def _parse_call(raw: Any) -> ModelToolCall:
    function = raw.get("function") if isinstance(raw, dict) else None
    if not isinstance(function, dict):
        return ModelToolCall(problem="The tool call has no function part.")
    name = function.get("name")
    if not isinstance(name, str) or not name.strip():
        return ModelToolCall(problem="The tool call has no tool name.")
    arguments = function.get("arguments")
    if isinstance(arguments, str):  # some models send the arguments as JSON text
        try:
            arguments = json.loads(arguments) if arguments.strip() else {}
        except ValueError:
            return ModelToolCall(name=name, problem=f"The arguments of {name} are not valid JSON.")
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        return ModelToolCall(name=name, problem=f"The arguments of {name} must be an object with named values.")
    return ModelToolCall(name=name.strip(), arguments=arguments)


class OllamaService:
    """Talks to Ollama over HTTP. Use as `async with OllamaService(config) as llm`."""

    def __init__(self, config: AiConfig, *, http: httpx.AsyncClient | None = None) -> None:
        self._config = config
        self._owns_http = http is None
        self._http = http or httpx.AsyncClient(timeout=config.timeout)

    @property
    def config(self) -> AiConfig:
        return self._config

    async def __aenter__(self) -> "OllamaService":
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    async def check_model(self) -> None:
        """Make sure Ollama runs, the model is installed and it can call tools. Raises an AiEngineError if not."""
        body = await self._post("/api/show", {"model": self._config.model}, retries=self._config.retries)
        capabilities = body.get("capabilities") if isinstance(body, dict) else None
        # older Ollama versions do not list capabilities, then the first chat request tells
        if isinstance(capabilities, list) and "tools" not in capabilities:
            raise ModelToolSupportError(
                f"The model {self._config.model} cannot call tools. Use one that can, for example: ollama pull llama3.2:3b"
            )

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ModelMessage:
        """One request to /api/chat, answered in full (no streaming)."""
        payload: dict[str, Any] = {
            "model": self._config.model,
            "messages": messages,
            "tools": tools,
            "stream": False,
            "options": {"temperature": self._config.temperature},
        }
        if self._config.num_ctx is not None:
            payload["options"]["num_ctx"] = self._config.num_ctx
        if self._config.keep_alive is not None:
            payload["keep_alive"] = self._config.keep_alive

        body = await self._post("/api/chat", payload, retries=self._config.retries)
        return parse_message(body)

    async def _post(self, path: str, payload: dict[str, Any], *, retries: int) -> Any:
        url = self._config.ollama_url + path
        delay = self._config.retry_delay
        for attempt in range(retries + 1):
            try:
                response = await self._http.post(url, json=payload, timeout=self._config.timeout)
            except httpx.TimeoutException as exc:
                # not retried: a slow CPU model that timed out once would most likely time out again
                raise OllamaTimeoutError(
                    f"Ollama took longer than {self._config.timeout:g} s to answer. "
                    "A CPU-only model can be slow, raise OLLAMA_TIMEOUT or try again."
                ) from exc
            except httpx.TransportError as exc:
                problem = OllamaConnectionError(f"Can't reach Ollama at {self._config.ollama_url}. Is it running?")
                if attempt < retries:
                    await self._wait(path, attempt, delay, type(exc).__name__)
                    delay *= 2
                    continue
                raise problem from exc

            if response.status_code >= 500 and attempt < retries:
                await self._wait(path, attempt, delay, f"HTTP {response.status_code}")
                delay *= 2
                continue
            if response.status_code >= 400:
                raise self._error_for(response)
            try:
                return response.json()
            except ValueError as exc:
                raise OllamaResponseError("Ollama sent a reply that is not valid JSON.") from exc
        raise AssertionError("unreachable")  # pragma: no cover

    async def _wait(self, path: str, attempt: int, delay: float, why: str) -> None:
        logger.warning("ollama request failed (%s), retry %d of %d in %.1f s: %s", why, attempt + 1, self._config.retries, delay, path)
        await asyncio.sleep(delay)

    def _error_for(self, response: httpx.Response) -> Exception:
        try:
            detail = str(response.json()["error"])
        except (ValueError, KeyError, TypeError):
            detail = f"HTTP {response.status_code}"
        if response.status_code == 404:
            return OllamaModelNotFoundError(
                f"Ollama returned an error: {detail}\nIf the model is not installed, run: ollama pull {self._config.model}"
            )
        return OllamaResponseError(f"Ollama returned an error: {detail}")
