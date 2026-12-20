"""Command-line chat: asks the local model questions about GitHub, with the MCP tools behind it.

    python chat.py                      interactive
    python chat.py "question here"      one answer and exit

The model loop is in the orchestration package, the MCP connection in mcp_client.
"""

import asyncio
import sys

import httpx

from mcp_client import McpClient, McpClientError, McpConnectionError, github_server_config
from orchestration import SYSTEM_PROMPT, OllamaError, run_turn, to_ollama_tools


def print_tool_call(name, args):
    print(f"  [tool] {name}({args})")


async def ask(question, http, client, tools, history):
    return (await run_turn(question, http, client, tools, history, on_tool_call=print_tool_call)).answer


def use_utf8_output() -> None:
    # the Windows console defaults to cp1252, so an answer with other characters
    # (quotes, dashes, names) crashed print() with UnicodeEncodeError
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


async def main():
    try:
        async with McpClient(github_server_config()) as client, httpx.AsyncClient(timeout=300) as http:
            return await chat_loop(client, http)
    except McpClientError as problem:
        # could not start the server, or lost it: nothing more can be answered
        print(problem)
        return 1


async def chat_loop(client, http):
    tools = to_ollama_tools(await client.list_tools())
    history = [{"role": "system", "content": SYSTEM_PROMPT}]

    # python chat.py "question here" -> one answer and exit
    if len(sys.argv) > 1:
        try:
            print(await ask(" ".join(sys.argv[1:]), http, client, tools, history))
        except OllamaError as problem:
            print(problem)
            return 1
        return 0

    print(f"Loaded tools: {', '.join(t['function']['name'] for t in tools)}")
    print("Ask about a GitHub repo. Empty line to quit.")
    while True:
        question = input("\nyou> ").strip()
        if not question:
            break
        try:
            print(await ask(question, http, client, tools, history))
        except OllamaError as problem:
            print(problem)
        except McpConnectionError as problem:
            print(problem)
            return 1
        except McpClientError as problem:  # a timeout or a protocol error, the server may still work
            print(problem)
    return 0


if __name__ == "__main__":
    use_utf8_output()
    sys.exit(asyncio.run(main()))
