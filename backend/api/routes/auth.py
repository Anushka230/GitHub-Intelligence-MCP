from fastapi import APIRouter, Request

from backend.api.deps import meta
from backend.api.security import Credentials, key_is_valid
from backend.schemas.auth import AuthStatus
from backend.schemas.common import ApiResponse

router = APIRouter(prefix="/auth", tags=["system"])


@router.get("/status", response_model=ApiResponse[AuthStatus], summary="Is a key needed, and is mine right")
async def auth_status(request: Request, credentials: Credentials):
    """Open for everyone, so a client knows whether to ask for a key. Wrong keys count as failed attempts."""
    required = request.app.state.settings.api_key is not None
    return ApiResponse(data=AuthStatus(auth_required=required, authenticated=key_is_valid(request, credentials)), meta=meta(request))
