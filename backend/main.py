"""Application factory. Run with: uvicorn backend.main:app"""

import asyncio
import logging
import re
import time
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from ai_engine import AiConfig, AiEngineError, OllamaService
from backend import __version__
from backend.api.router import api_router
from backend.config import Settings
from backend.db.session import Database
from backend.ratelimit import SlidingWindowLimiter
from backend.errors import ApiError, translate
from backend.logging_config import request_id_var, setup_logging
from backend.schemas.common import ApiErrorResponse, ErrorBody, Meta
from backend.services.ai_service import AiService
from backend.services.chat_service import ChatService
from backend.services.github_service import GithubService
from backend.services.mcp_service import McpService
from mcp_client import McpClient, McpClientError, github_server_config

logger = logging.getLogger("backend")
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

DESCRIPTION = """
REST API of the GitHub Intelligence assistant. A local Ollama model answers questions about GitHub by
calling read-only tools of an MCP server.

Every response has the same envelope: `{"success": true, "data": ..., "meta": {"request_id": ...}}`
or `{"success": false, "error": {"code": ..., "message": ...}, "meta": {...}}`.
"""
TAGS = [
    {"name": "chat", "description": "Ask the AI assistant, read stored conversations"},
    {"name": "repositories", "description": "Read-only GitHub data"},
    {"name": "mcp", "description": "The MCP tools behind the assistant"},
    {"name": "system", "description": "Health checks"},
]


def error_response(request: Request, error: ApiError) -> JSONResponse:
    body = ApiErrorResponse(
        error=ErrorBody(code=error.code, message=error.message, details=error.details),
        meta=Meta(request_id=getattr(request.state, "request_id", request_id_var.get())),
    )
    return JSONResponse(status_code=error.status_code, content=body.model_dump(mode="json"), headers=error.headers)


class TimeoutMiddleware:
    """Stops a request that takes longer than REQUEST_TIMEOUT and answers 504.

    A plain ASGI middleware, not @app.middleware("http"): cancelling the latter does not reach the
    route handler promptly, here the cancellation goes straight into it. A chat question has its own,
    longer limit (CHAT_TIMEOUT), the margin lets the chat's own, more specific 504 answer first.
    """

    def __init__(self, app, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    def limit(self, scope) -> float:
        if scope["method"] == "POST" and scope["path"].rstrip("/").endswith("/chat"):
            return self.settings.chat_timeout + 20
        return self.settings.request_timeout

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def tracking_send(message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await asyncio.wait_for(self.app(scope, receive, tracking_send), timeout=self.limit(scope))
        except (TimeoutError, asyncio.TimeoutError):
            logger.warning("request timed out", extra={"method": scope["method"], "path": scope["path"]})
            if started:  # the answer is already on its way, it can't be replaced
                return
            request = Request(scope, receive)
            response = error_response(request, ApiError(504, "request_timeout", "The request took too long and was stopped."))
            await response(scope, receive, send)


def _validation_details(exc: RequestValidationError) -> list[dict[str, str]]:
    # only where and what, never the submitted value: it can be a long message or something private
    return [{"field": ".".join(str(part) for part in e["loc"] if part != "body"), "message": e["msg"]} for e in exc.errors()]


def register_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError) -> JSONResponse:
        return error_response(request, exc)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        return error_response(request, ApiError(422, "validation_error", "The request is not valid.", _validation_details(exc)))

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        codes = {404: "not_found", 405: "method_not_allowed"}
        message = "That address does not exist." if exc.status_code == 404 else "That method is not allowed here."
        return error_response(request, ApiError(exc.status_code, codes.get(exc.status_code, "http_error"), message))

    async def _internal(request: Request, exc: Exception) -> JSONResponse:
        known = translate(exc)
        if known is not None:
            logger.warning("request failed: %s", known.code, extra={"error_code": known.code})
            return error_response(request, known)
        raise exc  # unknown: the middleware logs it and answers with a plain 500

    for kind in {AiEngineError, McpClientError, TimeoutError, asyncio.TimeoutError}:
        app.add_exception_handler(kind, _internal)


def create_app(
    settings: Settings | None = None,
    *,
    mcp_factory: Callable[[], McpClient] | None = None,
    llm: OllamaService | None = None,
    ai_config: AiConfig | None = None,
    configure_logging: bool = True,
) -> FastAPI:
    """Build the application. The arguments exist for tests: a fake MCP client, a fake Ollama."""
    settings = settings or Settings.from_env()
    ai_config = ai_config or AiConfig.from_env()
    if configure_logging:
        setup_logging(settings.log_level, settings.log_format)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database = Database(settings.database_url)
        await database.migrate()
        factory = mcp_factory or (
            lambda: McpClient(github_server_config(connect_timeout=settings.mcp_connect_timeout, call_timeout=settings.mcp_call_timeout))
        )
        mcp = McpService(factory, health_timeout=settings.health_timeout)
        service_llm = llm or OllamaService(ai_config)
        ai = AiService(
            service_llm, mcp, ai_config,
            chat_timeout=settings.chat_timeout, max_concurrent=settings.max_concurrent_chats, health_timeout=settings.health_timeout,
        )
        app.state.settings = settings
        app.state.auth_failures = SlidingWindowLimiter(settings.auth_fail_limit_per_minute)
        app.state.limiters = {
            "general": SlidingWindowLimiter(settings.rate_limit_per_minute),
            "chat": SlidingWindowLimiter(settings.chat_rate_limit_per_minute),
        }
        app.state.database = database
        app.state.mcp = mcp
        app.state.ai = ai
        app.state.github = GithubService(mcp)
        app.state.chat = ChatService(database, ai, max_message_chars=settings.max_message_chars, context_messages=settings.context_messages)
        app.state.started = time.monotonic()
        await mcp.start()
        if settings.api_key is None:
            logger.warning("API_KEY is not set: the API is open to everyone who can reach it")
        logger.info("backend started: version=%s model=%s", __version__, ai_config.model)
        try:
            yield
        finally:
            await mcp.close()
            if llm is None:
                await service_llm.aclose()
            await database.dispose()
            logger.info("backend stopped")

    app = FastAPI(
        title="GitHub Intelligence API",
        version=__version__,
        description=DESCRIPTION,
        openapi_tags=TAGS,
        lifespan=lifespan,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url="/redoc" if settings.docs_enabled else None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
    )
    register_handlers(app)
    app.add_middleware(TimeoutMiddleware, settings=settings)  # inside request_context, so the 504 gets the request id

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        supplied = request.headers.get("x-request-id", "")
        request_id = supplied if REQUEST_ID_RE.match(supplied) else uuid.uuid4().hex
        request.state.request_id = request_id
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        try:
            try:
                response = await call_next(request)
            except Exception:
                # a bug: the traceback goes to the log, the client gets a plain message and the request id
                logger.exception("unhandled error")
                response = error_response(request, ApiError(500, "internal_error", "Something went wrong on the server."))
            response.headers["X-Request-ID"] = request_id
            logger.info(
                "request", extra={
                    "method": request.method, "path": request.url.path, "status": response.status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
            return response
        finally:
            request_id_var.reset(token)

    # added last, so it is the outermost layer and every response (errors too) gets the CORS headers
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Request-ID", "Authorization"],
        expose_headers=["X-Request-ID"],
        allow_credentials=False,
        max_age=600,
    )
    app.include_router(api_router)
    return app


def build_default_app() -> FastAPI:
    from dotenv import load_dotenv

    from backend.config import PROJECT_ROOT

    load_dotenv(PROJECT_ROOT / ".env")  # GITHUB_TOKEN and the settings, real environment variables win
    return create_app()


def __getattr__(name: str):
    # uvicorn backend.main:app creates the app on first access, importing the module has no side effects
    if name == "app":
        application = build_default_app()
        globals()["app"] = application
        return application
    raise AttributeError(name)
