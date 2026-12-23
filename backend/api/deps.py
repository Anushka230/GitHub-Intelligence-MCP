"""Dependencies: the services live on app.state (made in the lifespan), routes ask for them here.
Tests replace any of them with app.dependency_overrides."""

from fastapi import Request

from backend.config import Settings
from backend.db.session import Database
from backend.schemas.common import Meta
from backend.services.ai_service import AiService
from backend.services.chat_service import ChatService
from backend.services.github_service import GithubService
from backend.services.mcp_service import McpService


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_database(request: Request) -> Database:
    return request.app.state.database


def get_mcp_service(request: Request) -> McpService:
    return request.app.state.mcp


def get_ai_service(request: Request) -> AiService:
    return request.app.state.ai


def get_chat_service(request: Request) -> ChatService:
    return request.app.state.chat


def get_github_service(request: Request) -> GithubService:
    return request.app.state.github


def meta(request: Request, **extra: int | None) -> Meta:
    return Meta(request_id=request.state.request_id, **extra)
