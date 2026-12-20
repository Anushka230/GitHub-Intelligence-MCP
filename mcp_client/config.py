"""How to reach one MCP server."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_CONNECT_TIMEOUT = 30.0  # seconds to start the server and finish the handshake
DEFAULT_CALL_TIMEOUT = 60.0  # seconds for one tool call


class ServerConfig(BaseModel):
    """Everything needed to start and talk to one MCP server.

    Only the stdio transport exists today. `transport` is part of the model so a
    later transport (for example HTTP) adds a field and a branch in McpClient,
    and callers keep passing a ServerConfig.
    """

    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1, description="Short name, used in logs and to tell servers apart")
    transport: Literal["stdio"] = "stdio"
    command: str = Field(min_length=1)
    args: list[str] = Field(default_factory=list)
    # repr=False: the environment can hold a token, it must not show up in logs or tracebacks
    env: dict[str, str] = Field(default_factory=dict, repr=False)
    cwd: str | None = None
    connect_timeout: float = Field(default=DEFAULT_CONNECT_TIMEOUT, gt=0)
    call_timeout: float = Field(default=DEFAULT_CALL_TIMEOUT, gt=0)
