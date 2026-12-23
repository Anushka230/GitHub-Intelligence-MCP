from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, Request

from backend.api.deps import get_github_service, meta
from backend.schemas.common import ApiErrorResponse, ApiResponse
from backend.services.github_service import GithubService
from models import CommitRow, IssueCounts, IssueRow, PullRequestRow, RepositoryDetails, RepositoryRow

router = APIRouter(prefix="/repositories", tags=["repositories"])
Service = Annotated[GithubService, Depends(get_github_service)]

NAME = r"^[A-Za-z0-9._-]{1,100}$"
Owner = Annotated[str, Path(pattern=NAME, description="GitHub user or organization", examples=["modelcontextprotocol"])]
Repo = Annotated[str, Path(pattern=NAME, description="Repository name", examples=["python-sdk"])]
State = Literal["open", "closed", "all"]
ERRORS = {
    404: {"model": ApiErrorResponse, "description": "Repository or user not found"},
    422: {"model": ApiErrorResponse}, 429: {"model": ApiErrorResponse, "description": "GitHub rate limit"},
    502: {"model": ApiErrorResponse}, 503: {"model": ApiErrorResponse}, 504: {"model": ApiErrorResponse},
}


@router.get("", response_model=ApiResponse[list[RepositoryRow]], summary="List repositories", responses=ERRORS)
async def repositories(
    request: Request,
    service: Service,
    owner: Annotated[str | None, Query(pattern=NAME, description="List the public repositories of this user or organization. Omit for the repositories of the backend's GitHub token (needs a token).")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    sort: Annotated[Literal["updated", "created", "pushed", "name"], Query(description="Only used with `owner`")] = "updated",
):
    return ApiResponse(data=await service.repositories(owner, limit, sort), meta=meta(request, limit=limit))


@router.get("/{owner}/{repo}", response_model=ApiResponse[RepositoryDetails], summary="Repository details", responses=ERRORS)
async def repository(owner: Owner, repo: Repo, request: Request, service: Service):
    return ApiResponse(data=await service.repository(owner, repo), meta=meta(request))


@router.get("/{owner}/{repo}/issues/counts", response_model=ApiResponse[IssueCounts], summary="Open and closed issue counts", responses=ERRORS)
async def issue_counts(owner: Owner, repo: Repo, request: Request, service: Service):
    """Pull requests are not counted."""
    return ApiResponse(data=await service.issue_counts(owner, repo), meta=meta(request))


@router.get("/{owner}/{repo}/issues", response_model=ApiResponse[list[IssueRow]], summary="List issues", responses=ERRORS)
async def issues(
    owner: Owner, repo: Repo, request: Request, service: Service,
    state: Annotated[State, Query()] = "open",
    limit: Annotated[int, Query(ge=1, le=30)] = 10,
):
    """Newest first. Pull requests are left out."""
    return ApiResponse(data=await service.issues(owner, repo, state, limit), meta=meta(request, limit=limit))


@router.get("/{owner}/{repo}/pull-requests", response_model=ApiResponse[list[PullRequestRow]], summary="List pull requests", responses=ERRORS)
async def pull_requests(
    owner: Owner, repo: Repo, request: Request, service: Service,
    state: Annotated[State, Query()] = "open",
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
):
    return ApiResponse(data=await service.pull_requests(owner, repo, state, limit), meta=meta(request, limit=limit))


@router.get("/{owner}/{repo}/commits", response_model=ApiResponse[list[CommitRow]], summary="Latest commits", responses=ERRORS)
async def commits(
    owner: Owner, repo: Repo, request: Request, service: Service,
    limit: Annotated[int, Query(ge=1, le=30)] = 10,
):
    return ApiResponse(data=await service.commits(owner, repo, limit), meta=meta(request, limit=limit))
