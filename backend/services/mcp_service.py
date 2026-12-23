"""The one MCP connection of the backend, with a reconnect when the server was lost."""

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from mcp_client import McpClient, McpConnectionError, ToolInfo, ToolResult

logger = logging.getLogger("backend.mcp")


class McpService:
    """Wraps an McpClient. It has list_tools() and call_tool() like the client, so the AI engine
    can use it directly and gets the reconnect for free."""

    def __init__(self, factory: Callable[[], McpClient], *, health_timeout: float = 10.0) -> None:
        self._factory = factory
        self._health_timeout = health_timeout
        self._client: McpClient | None = None
        self._lock = asyncio.Lock()

    @property
    def server_name(self) -> str:
        return self._client.name if self._client else "github"

    @property
    def connected(self) -> bool:
        return self._client is not None and self._client.connected

    async def start(self) -> None:
        """Try to connect. A server that cannot start does not stop the backend, the health check shows it."""
        try:
            await self._ensure()
        except Exception as exc:
            logger.error("MCP server not available at startup: %s", exc)

    async def _ensure(self) -> McpClient:
        async with self._lock:
            if self._client is not None and self._client.connected:
                return self._client
            await self._drop()
            client = self._factory()
            await client.connect()  # raises McpConnectionError / McpTimeoutError
            self._client = client
            logger.info("MCP server connected: %s", client.name)
            return client

    async def _drop(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            try:
                await client.close()
            except Exception:  # a dead connection may fail to close, nothing more to do
                logger.debug("closing a lost MCP connection failed", exc_info=True)

    async def list_tools(self, *, refresh: bool = False) -> list[ToolInfo]:
        client = await self._ensure()
        try:
            return await client.list_tools(refresh=refresh)
        except McpConnectionError:
            await self._forget(client)
            raise

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> ToolResult:
        client = await self._ensure()
        try:
            return await client.call_tool(name, arguments)
        except McpConnectionError:
            await self._forget(client)  # the next call starts the server again
            raise

    async def _forget(self, lost: McpClient) -> None:
        async with self._lock:
            if self._client is lost:
                await self._drop()

    async def health(self) -> tuple[bool, int | None, str | None]:
        """(connected, number of tools, problem). Asks the server, so a dead process is noticed."""
        try:
            tools = await asyncio.wait_for(self.list_tools(refresh=True), self._health_timeout)
        except asyncio.TimeoutError:
            return False, None, "The MCP server did not answer in time."
        except Exception as exc:
            logger.warning("MCP health check failed: %s", exc)
            return False, None, "The MCP server is not available."
        return True, len(tools), None

    async def close(self) -> None:
        async with self._lock:
            await self._drop()
