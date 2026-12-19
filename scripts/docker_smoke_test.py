"""Starts the Docker image as an MCP server over stdio and checks that it answers.

No GitHub call is made and no token is needed: it lists the tools, calls `hello`
and checks that no secret is part of the image.

    docker build -t github-intelligence-mcp .
    python scripts/docker_smoke_test.py            # image name defaults to github-intelligence-mcp
    python scripts/docker_smoke_test.py my-image
"""

import asyncio
import subprocess
import sys

from mcp import Client, StdioServerParameters

DEFAULT_IMAGE = "github-intelligence-mcp"
EXPECTED_TOOLS = 21  # 20 GitHub tools and hello


def image_contains_env_file(image: str) -> bool:
    result = subprocess.run(
        ["docker", "run", "--rm", "--entrypoint", "ls", image, "-a", "/app"],
        capture_output=True, text=True, check=True,
    )
    return ".env" in result.stdout.split()


async def check_server(image: str) -> None:
    params = StdioServerParameters(command="docker", args=["run", "-i", "--rm", image])
    async with Client(params) as client:
        tools = (await client.list_tools()).tools
        assert len(tools) == EXPECTED_TOOLS, f"expected {EXPECTED_TOOLS} tools, got {len(tools)}"
        missing_schema = [t.name for t in tools if not t.output_schema]
        assert not missing_schema, f"tools without an output schema: {missing_schema}"
        reply = await client.call_tool("hello", {"name": "docker"})
        assert "running" in reply.content[0].text, reply.content[0].text
    print(f"ok: {len(tools)} tools, hello answered")


def main() -> int:
    image = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_IMAGE
    assert not image_contains_env_file(image), "the image contains a .env file"
    print("ok: no .env file in the image")
    asyncio.run(check_server(image))
    return 0


if __name__ == "__main__":
    sys.exit(main())
