import asyncio
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

SERVER_FILE = Path(__file__).parent / "01_calculator_server.py"


async def main():
    # tell the client how to start the server (it runs as a child process)
    server = StdioServerParameters(command=sys.executable, args=[str(SERVER_FILE)])

    # entering the "async with" starts the server and does the handshake
    async with Client(server) as client:
        print("connected to:", client.server_info)
        print("protocol version:", client.protocol_version)
        print()

        result = await client.list_tools()
        print("tools found:", len(result.tools))
        for tool in result.tools:
            print(f"- {tool.name}: {tool.description}")
            print(f"    arguments: {list(tool.input_schema.get('properties', {}))}")
            print(f"    required:  {tool.input_schema.get('required', [])}")


asyncio.run(main())
