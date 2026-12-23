from typing import Any

from pydantic import BaseModel, Field


class ToolOut(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None = None


class ExecuteRequest(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict, description="Named arguments of the tool, checked against its input schema")


class ExecuteData(BaseModel):
    tool: str
    is_error: bool = Field(description="True when the tool ran and reported a failure, for example GitHub 404. The text then explains it.")
    text: str
    data: Any = None
    duration_ms: float
