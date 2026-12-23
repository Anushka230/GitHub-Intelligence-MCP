"""The AI engine: question -> model -> MCP tools -> model -> answer.

It knows two things only: an Ollama service and anything that behaves like McpClient
(`list_tools()` and `call_tool()`). It never talks to GitHub itself, and every tool call goes
through the MCP client, so the server's own validation always runs.
"""

import asyncio
import json
import logging
import time
from typing import Any, Callable, Iterable, Protocol

from ai_engine.config import AiConfig
from ai_engine.errors import AiEngineError
from ai_engine.models import AnswerResult, ModelMessage, ModelToolCall, StopReason, ToolExecution, ToolStatus
from ai_engine.ollama import OllamaService
from ai_engine.prompts import EMPTY_RESULT_TEXT, SYSTEM_PROMPT, TOO_MANY_CALLS_TEXT, TOO_MANY_ROUNDS_TEXT
from ai_engine.tools import clean_args, shorten, to_ollama_tools, usable_tools
from mcp_client import McpClientError, McpInvalidArgumentsError, McpTimeoutError, McpToolNotFoundError, ToolInfo

logger = logging.getLogger("ai_engine")


class ToolCaller(Protocol):
    """What the engine needs from an MCP client."""

    async def list_tools(self) -> list[ToolInfo]: ...

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any: ...


def _has_content(text: str, data: Any) -> bool:
    """False for an empty result. Depending on the SDK version an empty list arrives as no text or as "[]"."""
    if isinstance(data, (list, dict)) and not data:
        return False
    return text.strip() not in ("", "[]", "{}")


class AiEngine:
    """Answers questions with the tools of one MCP client. Questions are answered one at a time and
    share a conversation history, so a follow-up like "and the closed ones?" has its context."""

    def __init__(
        self,
        client: ToolCaller,
        llm: OllamaService,
        config: AiConfig | None = None,
        *,
        system_prompt: str = SYSTEM_PROMPT,
        allowed_tools: Iterable[str] | None = None,
        on_tool_execution: Callable[[ToolExecution], None] | None = None,
    ) -> None:
        self._client = client
        self._llm = llm
        self._config = config or llm.config
        self._system_prompt = system_prompt
        self._allowed = None if allowed_tools is None else list(allowed_tools)
        self._on_tool_execution = on_tool_execution
        self._schemas: dict[str, dict[str, Any]] = {}
        self._ollama_tools: list[dict[str, Any]] = []
        self._started = False
        self._history: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        self._lock = asyncio.Lock()

    @property
    def tool_names(self) -> list[str]:
        return list(self._schemas)

    @property
    def history(self) -> list[dict[str, Any]]:
        return [dict(message) for message in self._history]

    def reset(self) -> None:
        """Forget the conversation."""
        self._history = [{"role": "system", "content": self._system_prompt}]

    def restore_history(self, messages: Iterable[dict[str, str]]) -> None:
        """Start from an earlier conversation, for example one loaded from a database.

        Only plain user and assistant messages are taken (the tool messages of old questions are not
        needed to follow up), and the result is trimmed like a live conversation.
        """
        restored = [
            {"role": m["role"], "content": m["content"]}
            for m in messages
            if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)
        ]
        self._history = [self._history[0], *restored]
        self._trim_history()

    async def start(self, *, check_model: bool = True) -> list[str]:
        """Discover the tools and check the model. Called by the first ask() when not done before."""
        if check_model:
            await self._llm.check_model()
        tools = usable_tools(await self._client.list_tools(), self._allowed)
        self._schemas = {t.name: t.input_schema for t in tools}
        self._ollama_tools = to_ollama_tools(tools)
        self._started = True
        logger.info("ai engine ready: model=%s tools=%d", self._config.model, len(tools))
        return self.tool_names

    async def ask(self, question: str) -> AnswerResult:
        """Answer one question. Raises AiEngineError when the model fails and McpClientError when the
        server connection is lost. A failed question leaves no trace in the history."""
        question = question.strip()
        if not question:
            raise ValueError("The question is empty.")
        async with self._lock:
            if not self._started:
                await self.start()
            keep = len(self._history)
            try:
                result = await self._run(question)
            except (AiEngineError, McpClientError):
                del self._history[keep:]
                raise
            self._trim_history()
            return result

    async def _run(self, question: str) -> AnswerResult:
        started = time.perf_counter()
        self._history.append({"role": "user", "content": question})
        executions: list[ToolExecution] = []
        seen: set[str] = set()
        prompt_tokens = completion_tokens = rounds = 0
        answer = ""
        stopped: StopReason = "max_rounds"

        for round_number in range(1, self._config.max_rounds + 1):
            # once the tool budget is used up the model gets no tools, so it has to answer with what it has
            budget_left = len(executions) < self._config.max_tool_calls
            message = await self._llm.chat(self._history, self._ollama_tools if budget_left else [])
            rounds += 1
            prompt_tokens += message.prompt_tokens
            completion_tokens += message.completion_tokens
            self._history.append(message.as_history_entry())

            if not message.tool_calls:
                answer, stopped = message.content, "answered"
                break
            if not budget_left:
                answer, stopped = TOO_MANY_CALLS_TEXT, "max_tool_calls"
                break
            for call in message.tool_calls:
                execution = await self._execute(call, round_number, executions, seen)
                executions.append(execution)
        else:
            answer = TOO_MANY_ROUNDS_TEXT

        result = AnswerResult(
            question=question,
            answer=answer,
            model=self._config.model,
            stopped_reason=stopped,
            rounds=rounds,
            tool_executions=executions,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            duration_ms=(time.perf_counter() - started) * 1000,
        )
        logger.info(
            "question answered: stopped=%s rounds=%d tools=%s duration_ms=%.0f tokens=%d+%d",
            stopped, rounds, result.tools_used, result.duration_ms, prompt_tokens, completion_tokens,
        )
        return result

    async def _execute(
        self, call: ModelToolCall, round_number: int, done: list[ToolExecution], seen: set[str]
    ) -> ToolExecution:
        """Run one tool call of the model. A mistake of the model becomes the tool message, so it can fix it."""
        started = time.perf_counter()
        status: ToolStatus
        data: Any = None
        arguments: dict[str, Any] = {}

        if len(done) >= self._config.max_tool_calls:
            status, text = "skipped", "Not run: the limit of tool calls for this question is reached. Answer with what you have."
        elif call.problem is not None:
            status, text = "malformed", f"{call.problem} Call a tool again with a name and named arguments."
        elif call.name not in self._schemas:
            status = "unknown_tool"
            text = f"There is no tool named '{call.name}'. The tools are: {', '.join(self._schemas)}."
        else:
            arguments = clean_args(call.arguments, self._schemas[call.name])
            key = call.name + json.dumps(arguments, sort_keys=True, default=str)
            if key in seen:
                status = "duplicate"
                text = "You already called this tool with the same arguments, the result is above. Use it to answer."
            else:
                seen.add(key)
                status, text, data = await self._call(call.name, arguments)

        duration = (time.perf_counter() - started) * 1000
        execution = ToolExecution(
            round=round_number, tool=call.name, arguments=arguments, status=status,
            result_text=text, data=data, duration_ms=duration,
        )
        logger.info("tool %s: tool=%s status=%s duration_ms=%.0f", "executed" if status in ("ok", "tool_error") else "rejected", call.name, status, duration)

        # the tool message answers the model's call; text for the model is cut, the execution keeps all of it
        tool_message = {"role": "tool", "tool_name": call.name, "content": shorten(text if _has_content(text, data) else EMPTY_RESULT_TEXT, self._config.max_tool_chars)}
        self._history.append(tool_message)
        if self._on_tool_execution is not None:
            self._on_tool_execution(execution)
        return execution

    async def _call(self, name: str, arguments: dict[str, Any]) -> tuple[ToolStatus, str, Any]:
        try:
            result = await self._client.call_tool(name, arguments)
        except McpInvalidArgumentsError as mistake:
            return "invalid_arguments", str(mistake), None
        except McpToolNotFoundError as mistake:
            return "unknown_tool", str(mistake), None
        except McpTimeoutError as problem:
            return "timeout", str(problem), None
        except McpClientError:
            raise  # the connection or the protocol is broken, there is no tool message to write
        return ("tool_error" if result.is_error else "ok"), result.text, getattr(result, "data", None)

    def _trim_history(self) -> None:
        """Drop the oldest whole questions (with their tool messages) when the history is too long."""
        limit = self._config.max_history_messages
        body = self._history[1:]
        while len(body) > limit:
            next_turn = next((i for i, m in enumerate(body[1:], 1) if m["role"] == "user"), None)
            if next_turn is None:  # a single huge question, keep it whole
                break
            body = body[next_turn:]
        self._history = [self._history[0], *body]
