import asyncio
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

# same client code as 02 and 03, only the server file is different
SERVER_FILE = Path(__file__).parent.parent / "server.py"


def show(label, result):
    print(f"--- {label}")
    print("is_error:", result.is_error)
    # a list result comes back as one text block per item
    for block in result.content[:3]:
        print(block.text[:300])
    if len(result.content) > 3:
        print(f"... and {len(result.content) - 3} more blocks")
    print()


async def main():
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(SERVER_FILE)],
        cwd=str(SERVER_FILE.parent),
    )

    async with Client(server) as client:
        print("connected to:", client.server_info.name)
        print()

        tools = (await client.list_tools()).tools
        print(f"{len(tools)} tools found:")
        for tool in tools:
            required = tool.input_schema.get("required", [])
            optional = [
                name for name in tool.input_schema.get("properties", {}) if name not in required
            ]
            summary = tool.description.strip().split("\n")[0]
            print(f"- {tool.name}")
            print(f"    {summary}")
            print(f"    required: {required}  optional: {optional}")
        print()

        result = await client.call_tool(
            "get_repository_details", {"owner": "modelcontextprotocol", "repo": "python-sdk"}
        )
        show("get_repository_details(modelcontextprotocol, python-sdk)", result)

        result = await client.call_tool(
            "get_commits",
            {"owner": "modelcontextprotocol", "repo": "python-sdk", "limit": 2},
        )
        show("get_commits(limit=2)", result)

        result = await client.call_tool(
            "get_repository_details", {"owner": "octocat", "repo": "no-such-repo-xyz"}
        )
        show("get_repository_details on a repo that doesn't exist", result)


asyncio.run(main())
