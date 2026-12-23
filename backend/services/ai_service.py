"""The AI engine as a service: one shared Ollama connection, one engine per question."""

import asyncio
import logging

from ai_engine import AiConfig, AiEngine, AiEngineError, AnswerResult, OllamaService
from backend.services.mcp_service import McpService

logger = logging.getLogger("backend.ai")


class AiService:
    def __init__(self, llm: OllamaService, mcp: McpService, config: AiConfig, *, chat_timeout: float, max_concurrent: int, health_timeout: float) -> None:
        self._llm = llm
        self._mcp = mcp
        self._config = config
        self._chat_timeout = chat_timeout
        self._health_timeout = health_timeout
        self._slots = asyncio.Semaphore(max_concurrent)
        self._model_ok = False

    @property
    def model(self) -> str:
        return self._config.model

    @property
    def ollama_url(self) -> str:
        return self._config.ollama_url

    async def check_model(self) -> None:
        """Raises an AiEngineError when Ollama is down, the model is missing or cannot call tools."""
        await self._llm.check_model()
        self._model_ok = True

    async def answer(self, question: str, history: list[dict[str, str]]) -> AnswerResult:
        """Answer one question with the earlier messages as context.

        Waiting for a free slot counts towards the timeout, so a queue of slow questions
        cannot keep a request open for ever. Raises TimeoutError, AiEngineError or McpClientError.
        """

        async def run() -> AnswerResult:
            async with self._slots:
                if not self._model_ok:
                    await self.check_model()
                engine = AiEngine(self._mcp, self._llm, self._config)
                engine.restore_history(history)
                await engine.start(check_model=False)
                return await engine.ask(question)

        try:
            return await asyncio.wait_for(run(), self._chat_timeout)
        except AiEngineError:
            self._model_ok = False  # check again next time, the model or Ollama may have changed
            raise

    async def health(self) -> tuple[bool, bool | None, str | None]:
        """(ok, tool support, problem)"""
        try:
            await asyncio.wait_for(self.check_model(), self._health_timeout)
        except asyncio.TimeoutError:
            return False, None, "Ollama did not answer in time."
        except AiEngineError as exc:
            self._model_ok = False
            logger.warning("AI health check failed: %s", exc)
            return False, None, str(exc).splitlines()[0]
        return True, True, None
