"""The envelope every response has, so the frontend handles one shape."""

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class Meta(BaseModel):
    request_id: str = Field(description="Also sent as the X-Request-ID header, quote it when reporting a problem")
    total: int | None = Field(default=None, description="Total items for a paged list")
    limit: int | None = None
    offset: int | None = None


class ErrorBody(BaseModel):
    code: str = Field(description="Stable machine readable code, for example github_not_found")
    message: str
    details: Any = None


class ApiResponse(BaseModel, Generic[T]):
    """Success: success=true and data. Failure: success=false and error."""

    success: bool = True
    data: T
    meta: Meta


class ApiErrorResponse(BaseModel):
    success: bool = False
    error: ErrorBody
    meta: Meta
