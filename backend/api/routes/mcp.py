from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request

from ai_engine.tools import is_write_tool
from backend.api.deps import get_mcp_service, meta
from backend.errors import ApiError
from backend.schemas.common import ApiErrorResponse, ApiResponse
from backend.schemas.mcp import ExecuteData, ExecuteRequest, ToolOut
from backend.services.mcp_service import McpService

router = APIRouter(prefix="/mcp", tags=["mcp"])
Service = Annotated[McpService, Depends(get_mcp_service)]
ERRORS = {
    403: {"model": ApiErrorResponse, "description": "Not a read-only tool"},
    404: {"model": ApiErrorResponse, "description": "Unknown tool"},
    422: {"model": ApiErrorResponse, "description": "Arguments do not match the input schema"},
    503: {"model": ApiErrorResponse}, 504: {"model": ApiErrorResponse},
}


@router.get("/tools", response_model=ApiResponse[list[ToolOut]], summary="List the MCP tools", responses={503: {"model": ApiErrorResponse}})
async def tools(request: Request, service: Service):
    """Every tool the GitHub MCP server offers, with its description and JSON schemas."""
    found = await service.list_tools()
    data = [ToolOut(name=t.name, description=t.description, input_schema=t.input_schema, output_schema=t.output_schema) for t in found]
    return ApiResponse(data=data, meta=meta(request, total=len(data)))


@router.post("/tools/{tool_name}/execute", response_model=ApiResponse[ExecuteData], summary="Run one tool", responses=ERRORS)
async def execute(
    tool_name: Annotated[str, Path(pattern=r"^[A-Za-z0-9_.-]{1,100}$")],
    body: ExecuteRequest,
    request: Request,
    service: Service,
):
    """Run a read-only tool directly, without the AI model. The arguments are checked by the client and
    again by the server. A tool that ran but failed (for example GitHub 404) returns 200 with `is_error: true`
    and the explanation in `text`."""
    if is_write_tool(tool_name):
        raise ApiError(403, "tool_not_allowed", "Only read-only tools can be run through the API.")
    result = await service.call_tool(tool_name, body.arguments)
    data = ExecuteData(tool=result.tool, is_error=result.is_error, text=result.text, data=result.data, duration_ms=result.duration_ms)
    return ApiResponse(data=data, meta=meta(request))
