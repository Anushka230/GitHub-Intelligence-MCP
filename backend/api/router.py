from fastapi import APIRouter

from backend.api.routes import chat, health, mcp, repositories

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(chat.router)
api_router.include_router(repositories.router)
api_router.include_router(mcp.router)
api_router.include_router(health.router)
