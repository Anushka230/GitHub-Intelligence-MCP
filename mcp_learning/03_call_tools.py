import asyncio
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

SERVER_FILE = Path(__file__).parent / "01_calculator_server.py"


def show(label, result):
    print(label)
    print("  is_error:", result.is_error)
    for block in result.content:
        print(f"  content: type={block.type!r} text={block.text!r}")
    print("  structured_content:", result.structured_content)
    print()


async def main():
    server = StdioServerParameters(command=sys.executable, args=[str(SERVER_FILE)])

    async with Client(server) as client:
        result = await client.call_tool("add", {"a": 2, "b": 3})
        show("add(2, 3)", result)

        result = await client.call_tool("add", {"a": 1.5, "b": 2.25})
        show("add(1.5, 2.25)", result)

        result = await client.call_tool("current_time", {})
        show("current_time()", result)

        # what happens when the call is wrong?
        result = await client.call_tool("add", {"a": "two", "b": 3})
        show("add('two', 3)  <- wrong type", result)

        result = await client.call_tool("add", {"a": 2})
        show("add(2)  <- missing b", result)

        result = await client.call_tool("multiply", {"a": 2, "b": 3})
        show("multiply(2, 3)  <- no such tool", result)


asyncio.run(main())
