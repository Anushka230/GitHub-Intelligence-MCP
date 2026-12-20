"""A reusable client for one MCP server: connect, discover tools, call them, close.

It knows nothing about GitHub, FastAPI or an LLM, so an API backend, the chat
client or a test can all use it. A second server only needs another ServerConfig.

    async with McpClient(github_server_config()) as client:
        tools = await client.list_tools()
        result = await client.call_tool("get_branches", {"owner": "python", "repo": "cpython"})

The connection lives in its own background task, which owns the SDK transport from
start to end. That is why connect() and close() may be called from different tasks,
and why every coroutine here can be used from any task of the application.
"""

import asyncio
import logging
import time
from collections.abc import Mapping
from typing import Any

import anyio
from mcp import Client, StdioServerParameters, types
from mcp.shared.exceptions import MCPError

from mcp_client.config import ServerConfig
from mcp_client.errors import (
    McpClientError,
    McpConnectionError,
    McpNotConnectedError,
    McpProtocolError,
    McpTimeoutError,
)
from mcp_client.models import ToolInfo, ToolResult
from mcp_client.registry import ToolRegistry
from mcp_client.validation import validate_arguments

try:  # Python 3.11 and later have it built in
    BaseExceptionGroup
except NameError:  # pragma: no cover
    from exceptiongroup import BaseExceptionGroup

logger = logging.getLogger("mcp_client")

STOP_TIMEOUT = 5.0  # seconds a server gets to shut down before its task is cancelled


def _leaf(exc: BaseException) -> BaseException:
    # the SDK runs its transport in a task group, so the real error arrives wrapped in an ExceptionGroup
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    return exc


def _translate(exc: BaseException, doing: str) -> McpClientError:
    """Turn whatever the SDK, anyio or the OS raised into one of our errors."""
    leaf = _leaf(exc)
    if isinstance(leaf, McpClientError):
        return leaf
    # asyncio.TimeoutError is a different class from TimeoutError before Python 3.11. Checked before OSError, which TimeoutError subclasses
    if isinstance(leaf, (TimeoutError, asyncio.TimeoutError)):
        return McpTimeoutError(f"{doing} timed out.")
    if isinstance(leaf, MCPError):
        if leaf.code == types.CONNECTION_CLOSED:
            return McpConnectionError("The server closed the connection.")
        return McpProtocolError(leaf.message, leaf.code)
    if isinstance(leaf, (anyio.ClosedResourceError, anyio.BrokenResourceError, anyio.EndOfStream)):
        return McpConnectionError("The connection to the server was lost.")
    if isinstance(leaf, OSError):
        return McpConnectionError(f"Could not start the server ({leaf.__class__.__name__}).")
    # only the class name goes into the message, the details are in the log
    return McpClientError(f"{doing} failed: {leaf.__class__.__name__}")


class McpClient:
    """One connection to one MCP server over stdio."""

    def __init__(self, config: ServerConfig, *, registry: ToolRegistry | None = None) -> None:
        self._config = config
        self._registry = registry if registry is not None else ToolRegistry()
        self._session: Client | None = None
        self._task: asyncio.Task[None] | None = None
        self._stop: asyncio.Event | None = None
        self._embedded_server: Any = None

    @classmethod
    def for_server(
        cls, server: Any, *, name: str = "embedded", registry: ToolRegistry | None = None, **timeouts: float
    ) -> "McpClient":
        """Talk to an MCPServer object in the same process, without a subprocess.

        Meant for tests and for embedding. Everything else behaves the same.
        `timeouts` are connect_timeout and call_timeout.
        """
        client = cls(ServerConfig(name=name, command="in-process", **timeouts), registry=registry)
        client._embedded_server = server
        return client

    @property
    def name(self) -> str:
        return self._config.name

    @property
    def connected(self) -> bool:
        return self._session is not None

    @property
    def registry(self) -> ToolRegistry:
        return self._registry

    async def __aenter__(self) -> "McpClient":
        await self.connect()
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.close()

    async def connect(self) -> None:
        """Start the server, finish the handshake and discover its tools. Does nothing when connected."""
        if self.connected:
            return
        ready: asyncio.Future[tuple[Client, list[ToolInfo]]] = asyncio.get_running_loop().create_future()
        stop = asyncio.Event()
        task = asyncio.create_task(self._run(ready, stop), name=f"mcp-client-{self.name}")
        logger.info("connecting: server=%s transport=%s", self.name, self._config.transport)
        try:
            session, tools = await asyncio.wait_for(ready, self._config.connect_timeout)
        except BaseException as exc:
            await self._stop_task(task, stop, graceful=False)
            if not isinstance(exc, Exception):  # cancelled or interrupted, not a connection problem
                raise
            error = _translate(exc, "Connecting")
            logger.error("connect failed: server=%s error=%s", self.name, error, exc_info=exc)
            raise error from exc
        self._session, self._task, self._stop = session, task, stop
        task.add_done_callback(self._on_task_done)
        self._registry.replace_server(self.name, tools)
        logger.info("connected: server=%s tools=%d", self.name, len(tools))

    async def list_tools(self, *, refresh: bool = False) -> list[ToolInfo]:
        """The tools found on connect. refresh=True asks the server again."""
        session = self._require_session()
        if refresh:
            try:
                with anyio.fail_after(self._config.call_timeout):
                    tools = await self._fetch_tools(session)
            except Exception as exc:
                raise await self._fail(exc, "Listing tools") from exc
            self._registry.replace_server(self.name, tools)
        return self._registry.tools(self.name)

    async def call_tool(
        self, name: str, arguments: Mapping[str, Any] | None = None, *, timeout: float | None = None
    ) -> ToolResult:
        """Call a tool by name.

        Raises McpToolNotFoundError and McpInvalidArgumentsError before anything is sent,
        McpTimeoutError, McpConnectionError or McpProtocolError when the call itself fails.
        A tool that ran and reported a failure comes back as ToolResult(is_error=True).
        """
        session = self._require_session()
        tool = self._registry.get(name, self.name)
        args = validate_arguments(tool, arguments)

        logger.info("tool call started: server=%s tool=%s arguments=%s", self.name, name, sorted(args))
        started = time.perf_counter()
        try:
            with anyio.fail_after(timeout if timeout is not None else self._config.call_timeout):
                raw = await session.call_tool(name, args)
        except Exception as exc:
            elapsed = (time.perf_counter() - started) * 1000
            error = await self._fail(exc, f"Calling {name}")
            logger.error("tool call failed: server=%s tool=%s duration_ms=%.0f error=%s", self.name, name, elapsed, error)
            raise error from exc

        result = ToolResult.from_mcp(self.name, name, raw, (time.perf_counter() - started) * 1000)
        logger.info(
            "tool call finished: server=%s tool=%s status=%s duration_ms=%.0f",
            self.name, name, "tool_error" if result.is_error else "ok", result.duration_ms,
        )
        return result

    async def close(self) -> None:
        """Close the connection and stop the server process. Safe to call twice."""
        task, stop = self._task, self._stop
        self._session = self._task = self._stop = None
        self._registry.remove_server(self.name)
        if task is not None and stop is not None:
            await self._stop_task(task, stop)
            logger.info("closed: server=%s", self.name)

    # -- helpers ---------------------------------------------------------------

    def _sdk_target(self) -> Any:
        if self._embedded_server is not None:
            return self._embedded_server
        return StdioServerParameters(
            command=self._config.command,
            args=self._config.args,
            env=self._config.env or None,
            cwd=self._config.cwd,
        )

    def _require_session(self) -> Client:
        if self._session is None:
            raise McpNotConnectedError(f"Not connected to '{self.name}', call connect() first.")
        return self._session

    async def _fetch_tools(self, session: Client) -> list[ToolInfo]:
        tools: list[ToolInfo] = []
        cursor: str | None = None
        while True:
            page = await session.list_tools(cursor=cursor)
            tools.extend(ToolInfo.from_mcp(self.name, tool) for tool in page.tools)
            cursor = page.next_cursor
            if not cursor:
                return tools

    async def _fail(self, exc: Exception, doing: str) -> McpClientError:
        """Translate an error, and drop the connection when it is gone."""
        error = _translate(exc, doing)
        if isinstance(error, McpConnectionError):
            await self.close()
        return error

    async def _run(self, ready: "asyncio.Future[tuple[Client, list[ToolInfo]]]", stop: asyncio.Event) -> None:
        """Owns the connection: opens it, reports ready, waits for the stop signal, closes it."""
        try:
            async with Client(self._sdk_target()) as session:
                tools = await self._fetch_tools(session)
                if not ready.done():
                    ready.set_result((session, tools))
                await stop.wait()
        except BaseException as exc:
            if ready.done():
                raise  # the connection broke after it was ready, or was cancelled: _on_task_done reports it
            # failed before it was ready: connect() raises it
            ready.set_exception(exc if isinstance(exc, Exception) else McpConnectionError("Connection cancelled."))
            if not isinstance(exc, Exception):
                raise

    def _on_task_done(self, task: "asyncio.Task[None]") -> None:
        if task is not self._task:
            return
        # the server ended or crashed by itself: later calls must say "not connected"
        self._session = self._task = self._stop = None
        self._registry.remove_server(self.name)
        if not task.cancelled() and task.exception() is not None:
            logger.warning("connection ended: server=%s error=%s", self.name, _translate(task.exception(), "Connection"))

    async def _stop_task(self, task: "asyncio.Task[None]", stop: asyncio.Event, *, graceful: bool = True) -> None:
        """Let the connection task finish by itself, or cancel it. Never raises the task's own error."""
        if graceful:
            stop.set()
            await asyncio.wait({task}, timeout=STOP_TIMEOUT)
            if not task.done():
                logger.warning("server did not stop in %.0f s, cancelling: server=%s", STOP_TIMEOUT, self.name)
        if not task.done():
            task.cancel()
            await asyncio.wait({task})
        if not task.cancelled() and task.exception() is not None:
            logger.debug("connection task of %s ended with %r", self.name, task.exception())
