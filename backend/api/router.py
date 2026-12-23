from fastapi import APIRouter

from backend.api.routes import auth, chat, health, mcp, repositories
from backend.api.security import Protected

api_router = APIRouter(prefix="/api/v1")
# open: liveness and the auth status. Everything else needs the API key (when one is set) and is rate limited.
api_router.include_router(auth.router)
api_router.include_router(health.open_router)
api_router.include_router(health.router, dependencies=Protected)
api_router.include_router(chat.router, dependencies=Protected)
api_router.include_router(repositories.router, dependencies=Protected)
api_router.include_router(mcp.router, dependencies=Protected)
