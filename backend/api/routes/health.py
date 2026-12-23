import time
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from backend import __version__
from backend.api.deps import get_ai_service, get_database, get_mcp_service, meta
from backend.db.session import Database
from backend.schemas.common import ApiResponse
from backend.schemas.health import AiHealthData, HealthData, McpHealthData
from backend.services.ai_service import AiService
from backend.services.mcp_service import McpService

router = APIRouter(prefix="/health", tags=["system"])
open_router = APIRouter(prefix="/health", tags=["system"])  # the liveness check needs no key and no rate limit
DOWN = {503: {"model": ApiResponse[HealthData], "description": "A dependency is down"}}


def _reply(request: Request, data: HealthData) -> ApiResponse | JSONResponse:
    body = ApiResponse(success=data.status == "ok", data=data, meta=meta(request))
    if data.status == "ok":
        return body
    return JSONResponse(status_code=503, content=body.model_dump(mode="json"))


@open_router.get("", response_model=ApiResponse[HealthData], summary="Is the backend up", responses=DOWN)
async def health(request: Request, db: Annotated[Database, Depends(get_database)]):
    """Liveness plus the database. It does not call Ollama or the MCP server, see `/health/ai` and `/health/mcp`."""
    try:
        await db.ping()
    except Exception:
        return _reply(request, HealthData(status="down", version=__version__, detail="The database is not available."))
    uptime = time.monotonic() - request.app.state.started
    return _reply(request, HealthData(status="ok", version=__version__, uptime_seconds=round(uptime, 1)))


@router.get("/ai", response_model=ApiResponse[AiHealthData], summary="Is the local AI model usable", responses=DOWN)
async def health_ai(request: Request, ai: Annotated[AiService, Depends(get_ai_service)]):
    """Asks Ollama whether the configured model is installed and can call tools."""
    ok, tool_support, problem = await ai.health()
    data = AiHealthData(status="ok" if ok else "down", model=ai.model, ollama_url=ai.ollama_url, tool_support=tool_support, detail=problem)
    return _reply(request, data)


@router.get("/mcp", response_model=ApiResponse[McpHealthData], summary="Is the GitHub MCP server usable", responses=DOWN)
async def health_mcp(request: Request, mcp: Annotated[McpService, Depends(get_mcp_service)]):
    """Asks the MCP server for its tools, and reconnects when the connection was lost."""
    ok, count, problem = await mcp.health()
    data = McpHealthData(status="ok" if ok else "down", server=mcp.server_name, connected=ok, tool_count=count, detail=problem)
    return _reply(request, data)
