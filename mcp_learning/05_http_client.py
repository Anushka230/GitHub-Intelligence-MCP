import asyncio
import socket

from mcp import Client

HOST = "127.0.0.1"
PORT = 8000
URL = f"http://{HOST}:{PORT}/mcp"


def server_is_up():
    try:
        socket.create_connection((HOST, PORT), timeout=2).close()
        return True
    except OSError:
        return False


async def main():
    # a URL string instead of StdioServerParameters, that's the only difference
    async with Client(URL) as client:
        print("connected to:", client.server_info.name)

        tools = await client.list_tools()
        print("tools:", [tool.name for tool in tools.tools])

        result = await client.call_tool("add", {"a": 2, "b": 3})
        print("add(2, 3) ->", result.content[0].text)

        result = await client.call_tool("current_time", {})
        print("current_time() ->", result.content[0].text)


if server_is_up():
    asyncio.run(main())
else:
    print("nothing is listening on", URL)
    print("start the server first:  python mcp_learning\\05_http_server.py")
