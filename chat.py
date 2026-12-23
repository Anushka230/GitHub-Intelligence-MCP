"""Command line chat: a local Ollama model answers questions about GitHub through the MCP tools.

All the logic is in ai_engine (model, tool loop) and mcp_client (server connection), this file only
reads the questions and prints the answers.
"""

import asyncio
import logging
import os
import sys

from dotenv import load_dotenv

from ai_engine import AiConfig, AiEngine, AiEngineError, AnswerResult, ToolExecution, OllamaService
from mcp_client import McpClient, McpClientError, McpConnectionError, github_server_config
from mcp_client.servers import PROJECT_ROOT


def use_utf8_output() -> None:
    # the Windows console defaults to cp1252, so an answer with other characters
    # (quotes, dashes, names) crashed print() with UnicodeEncodeError
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def show_execution(execution: ToolExecution) -> None:
    note = "" if execution.status == "ok" else f" -> {execution.status}"
    print(f"  [tool] {execution.tool}({execution.arguments}){note}", flush=True)


def show_summary(result: AnswerResult) -> None:
    tools = ", ".join(result.tools_used) or "none"
    print(
        f"  [done] model={result.model} rounds={result.rounds} tools={tools} "
        f"time={result.duration_ms / 1000:.1f}s tokens={result.prompt_tokens}+{result.completion_tokens}",
        flush=True,
    )


def setup_logging() -> None:
    # AI_LOG_LEVEL=INFO shows every model request and tool call, the default stays quiet
    level = os.environ.get("AI_LOG_LEVEL", "").upper()
    if level in ("DEBUG", "INFO", "WARNING"):
        logging.basicConfig(level=level, format="%(asctime)s %(name)s %(message)s", stream=sys.stderr)


async def main() -> int:
    try:
        config = AiConfig.from_env()
    except ValueError as problem:
        print(problem)
        return 1
    try:
        async with McpClient(github_server_config()) as client, OllamaService(config) as llm:
            engine = AiEngine(client, llm, config, on_tool_execution=show_execution)
            return await chat_loop(engine)
    except McpClientError as problem:
        # could not start the server, or lost it: nothing more can be answered
        print(problem)
        return 1


async def chat_loop(engine: AiEngine) -> int:
    # python chat.py "question here" -> one answer and exit
    if len(sys.argv) > 1:
        try:
            result = await engine.ask(" ".join(sys.argv[1:]))
        except AiEngineError as problem:
            print(problem)
            return 1
        print(result.answer)
        show_summary(result)
        return 0

    try:
        names = await engine.start()
    except AiEngineError as problem:
        print(problem)
        return 1
    print(f"Loaded tools: {', '.join(names)}")
    print("Ask about a GitHub repo. Empty line to quit.")
    while True:
        question = input("\nyou> ").strip()
        if not question:
            break
        try:
            result = await engine.ask(question)
            print(result.answer)
            show_summary(result)
        except AiEngineError as problem:
            print(problem)
        except McpConnectionError as problem:
            print(problem)
            return 1
        except McpClientError as problem:  # a timeout or a protocol error, the server may still work
            print(problem)
    return 0


if __name__ == "__main__":
    load_dotenv(PROJECT_ROOT / ".env")  # the settings of .env.example, real environment variables win
    use_utf8_output()
    setup_logging()
    sys.exit(asyncio.run(main()))
