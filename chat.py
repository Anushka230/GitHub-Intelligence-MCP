import asyncio
import os
import sys

import httpx

from mcp_client import (
    McpClient,
    McpClientError,
    McpConnectionError,
    McpInvalidArgumentsError,
    McpToolNotFoundError,
    github_server_config,
)

# both can be changed with environment variables, Docker Compose sets them to reach the ollama service
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/chat")
MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2:3b")
MAX_ROUNDS = 5  # stop if the model keeps calling tools forever
# an empty list comes back as no text at all, and the small model then tends to invent items
EMPTY_RESULT_TEXT = "No results. The tool worked and the list is empty. Tell the user nothing was found, do not make up items."

SYSTEM_PROMPT = (
    "You answer questions about GitHub repositories. "
    "Use the tools to get real data, never guess numbers. "
    "If a tool returns an error, tell the user what went wrong. "
    "To list issues, call list_issues, it already shows the newest first. "
    "For old, stale or long-open issues call get_old_issues. "
    "For the issues of one person, or issues nobody is assigned to, call get_issues_by_assignee. "
    "For issues with a label call get_issues_by_label. "
    "Use search_issues only when the user gives words to search for, "
    "and then set sort to newest if they want the newest matches."
)


class OllamaError(Exception):
    pass


def to_ollama_tools(mcp_tools):
    # Ollama wants the same info the MCP server gives us, just wrapped differently
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description or "",
                "parameters": tool.input_schema,
            },
        }
        for tool in mcp_tools
    ]


def clean_args(args, schema):
    # the 3B model likes to add made-up arguments (stars=None etc.),
    # keep only the ones the tool really has and drop empty values
    allowed = schema.get("properties", {})
    return {k: v for k, v in args.items() if k in allowed and v is not None}


async def ask_ollama(http, messages, tools):
    try:
        response = await http.post(
            OLLAMA_URL,
            json={"model": MODEL, "messages": messages, "tools": tools, "stream": False},
        )
    except httpx.ConnectError:
        raise OllamaError("Can't reach Ollama at localhost:11434. Is it running?")
    except httpx.TimeoutException:
        raise OllamaError("Ollama took too long to answer. A small CPU-only model can be slow, try again.")

    if response.status_code >= 400:
        raise OllamaError(error_text(response))
    return response.json()["message"]


def error_text(response):
    # Ollama sends {"error": "..."} when something is wrong
    try:
        detail = response.json()["error"]
    except (ValueError, KeyError, TypeError):
        detail = f"HTTP {response.status_code}"
    text = f"Ollama returned an error: {detail}"
    if response.status_code == 404:
        text += f"\nIf the model is not installed, run: ollama pull {MODEL}"
    return text


async def answer(question, http, client, tools, history):
    schemas = {t["function"]["name"]: t["function"]["parameters"] for t in tools}
    start = len(history)
    history.append({"role": "user", "content": question})

    for _ in range(MAX_ROUNDS):
        try:
            message = await ask_ollama(http, history, tools)
        except OllamaError:
            # forget this question, so the next one starts from a clean history
            del history[start:]
            raise
        history.append(message)

        calls = message.get("tool_calls")
        if not calls:
            return message.get("content", "")

        for call in calls:
            name = call["function"]["name"]
            args = clean_args(call["function"]["arguments"], schemas.get(name, {}))
            print(f"  [tool] {name}({args})")
            try:
                text = (await client.call_tool(name, args)).text or EMPTY_RESULT_TEXT
            except (McpInvalidArgumentsError, McpToolNotFoundError) as mistake:
                # the model made the mistake, so it gets the message and can try again
                text = str(mistake)
            history.append({"role": "tool", "tool_name": name, "content": text})

    return "I called too many tools without getting an answer."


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
            print(await answer(" ".join(sys.argv[1:]), http, client, tools, history))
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
            print(await answer(question, http, client, tools, history))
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
