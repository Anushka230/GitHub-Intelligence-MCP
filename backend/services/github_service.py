"""Read-only GitHub data. Every call goes through the MCP server, so its validation and limits apply."""

import logging
from typing import Any, TypeVar

from mcp_client import McpResponseError
from backend.errors import ApiError, map_tool_error
from backend.services.mcp_service import McpService
from models import CommitRow, IssueCounts, IssueRow, PullRequestRow, RepositoryDetails, RepositoryRow

logger = logging.getLogger("backend.github")
T = TypeVar("T")


class GithubService:
    def __init__(self, mcp: McpService) -> None:
        self._mcp = mcp

    async def _call(self, tool: str, arguments: dict[str, Any], parse_as: Any) -> Any:
        result = await self._mcp.call_tool(tool, arguments)
        if result.is_error:
            raise map_tool_error(result.text)
        try:
            return result.parse(parse_as)
        except McpResponseError:
            logger.error("tool %s returned data of an unexpected shape", tool)
            raise ApiError(502, "bad_tool_result", "The MCP server sent data in an unexpected form.") from None

    async def repositories(self, owner: str | None, limit: int, sort: str) -> list[RepositoryRow]:
        if owner:
            return await self._call("get_repositories", {"owner": owner, "limit": limit, "sort": sort}, list[RepositoryRow])
        return await self._call("list_my_repos", {"limit": limit}, list[RepositoryRow])

    async def repository(self, owner: str, repo: str) -> RepositoryDetails:
        return await self._call("get_repository_details", {"owner": owner, "repo": repo}, RepositoryDetails)

    async def issues(self, owner: str, repo: str, state: str, limit: int) -> list[IssueRow]:
        return await self._call("list_issues", {"owner": owner, "repo": repo, "state": state, "limit": limit}, list[IssueRow])

    async def issue_counts(self, owner: str, repo: str) -> IssueCounts:
        return await self._call("get_issue_counts", {"owner": owner, "repo": repo}, IssueCounts)

    async def pull_requests(self, owner: str, repo: str, state: str, limit: int) -> list[PullRequestRow]:
        return await self._call(
            "get_pull_requests", {"owner": owner, "repo": repo, "state": state, "limit": limit}, list[PullRequestRow]
        )

    async def commits(self, owner: str, repo: str, limit: int) -> list[CommitRow]:
        return await self._call("get_commits", {"owner": owner, "repo": repo, "limit": limit}, list[CommitRow])
