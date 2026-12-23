"""Authentication with one API key, and the rate limits. Both are FastAPI dependencies."""

import math
import secrets
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.errors import ApiError

# auto_error=False: this module answers with the API's own error envelope. The scheme is still
# listed in the OpenAPI document, so Swagger UI shows an Authorize button.
bearer = HTTPBearer(auto_error=False, description="The API key (API_KEY of the backend).")
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]


def client_address(request: Request) -> str:
    """Who is calling. Behind a trusted proxy the last X-Forwarded-For entry (the one the proxy added)."""
    if request.app.state.settings.trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        last = forwarded.split(",")[-1].strip()
        if last:
            return last
    return request.client.host if request.client else "unknown"


def _wait_header(seconds: float) -> dict[str, str]:
    return {"Retry-After": str(max(1, math.ceil(seconds)))}


def key_is_valid(request: Request, credentials: HTTPAuthorizationCredentials | None) -> bool:
    """True when the request carries the right key. A wrong key counts as a failed attempt of its client,
    and a client with too many of them is blocked (ApiError 429), so the key cannot be guessed."""
    expected = request.app.state.settings.api_key
    if expected is None:
        return True
    limiter = request.app.state.auth_failures
    address = client_address(request)
    wait = limiter.retry_after(address)
    if wait is not None:
        raise ApiError(429, "too_many_failed_attempts", "Too many wrong API keys. Try again later.", headers=_wait_header(wait))
    if credentials is None:
        return False  # nothing was tried, so nothing is counted
    if secrets.compare_digest(credentials.credentials.encode(), expected.encode()):
        return True
    limiter.record(address)
    return False


async def require_api_key(request: Request, credentials: Credentials) -> None:
    if not key_is_valid(request, credentials):
        raise ApiError(401, "unauthorized", "A valid API key is required.", headers={"WWW-Authenticate": "Bearer"})


def _limit(scope: str):
    async def dependency(request: Request) -> None:
        limiter = request.app.state.limiters[scope]
        wait = limiter.hit(client_address(request))
        if wait is not None:
            raise ApiError(429, "rate_limited", "Too many requests. Slow down.", headers=_wait_header(wait))

    return dependency


limit_general = _limit("general")
limit_chat = _limit("chat")

# every route except the liveness check and the auth status
Protected = [Depends(require_api_key), Depends(limit_general)]
