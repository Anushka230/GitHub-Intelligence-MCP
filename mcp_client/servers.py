"""Ready-made ServerConfig for the servers this project knows about."""

import os
import sys
from pathlib import Path

from mcp_client.config import DEFAULT_CALL_TIMEOUT, DEFAULT_CONNECT_TIMEOUT, ServerConfig

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def github_server_environment() -> dict[str, str]:
    """The environment the GitHub server needs on top of the few variables the MCP SDK passes on.

    The SDK gives a child process only a short list of safe variables, so the token has to be
    passed on on purpose. Locally the server also reads .env itself, in a container it does not.
    Only the token is passed, and only to the server process.
    """
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    return {"GITHUB_TOKEN": token} if token else {}


def github_server_config(
    *,
    root: Path = PROJECT_ROOT,
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    call_timeout: float = DEFAULT_CALL_TIMEOUT,
) -> ServerConfig:
    """Start server.py of this project with the interpreter that is running now."""
    return ServerConfig(
        name="github",
        command=sys.executable,
        args=[str(root / "server.py")],
        cwd=str(root),
        env=github_server_environment(),
        connect_timeout=connect_timeout,
        call_timeout=call_timeout,
    )
