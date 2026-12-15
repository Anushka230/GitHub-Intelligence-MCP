import asyncio
import sys
from pathlib import Path

import httpx
from mcp import Client, StdioServerParameters

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "llama3.2:3b"
MAX_ROUNDS = 5  # stop if the model keeps calling tools forever

HERE = Path(__file__).parent
SYSTEM_PROMPT = (
    "You answer questions about GitHub repositories. "
    "Use the tools to get real data, never guess numbers. "
    "If a tool returns an error, tell the user what went wrong. "
    "When the user asks for the newest or latest issues, call search_issues "
    "with sort set to newest."
)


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
    response = await http.post(
        OLLAMA_URL,
        json={"model": MODEL, "messages": messages, "tools": tools, "stream": False},
    )
    response.raise_for_status()
    return response.json()["message"]


async def answer(question, http, client, tools, history):
    schemas = {t["function"]["name"]: t["function"]["parameters"] for t in tools}
    history.append({"role": "user", "content": question})

    for _ in range(MAX_ROUNDS):
        message = await ask_ollama(http, history, tools)
        history.append(message)

        calls = message.get("tool_calls")
        if not calls:
            return message.get("content", "")

        for call in calls:
            name = call["function"]["name"]
            args = clean_args(call["function"]["arguments"], schemas.get(name, {}))
            print(f"  [tool] {name}({args})")
            result = await client.call_tool(name, args)
            text = "\n".join(block.text for block in result.content)
            history.append({"role": "tool", "tool_name": name, "content": text})

    return "I called too many tools without getting an answer."


async def main():
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(HERE / "server.py")],
        cwd=str(HERE),
    )

    async with Client(server) as client, httpx.AsyncClient(timeout=300) as http:
        tools = to_ollama_tools((await client.list_tools()).tools)
        history = [{"role": "system", "content": SYSTEM_PROMPT}]

        # python chat.py "question here" -> one answer and exit
        if len(sys.argv) > 1:
            print(await answer(" ".join(sys.argv[1:]), http, client, tools, history))
            return

        print(f"Loaded tools: {', '.join(t['function']['name'] for t in tools)}")
        print("Ask about a GitHub repo. Empty line to quit.")
        while True:
            question = input("\nyou> ").strip()
            if not question:
                break
            print(await answer(question, http, client, tools, history))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except httpx.ConnectError:
        print("Can't reach Ollama at localhost:11434. Is it running?")
