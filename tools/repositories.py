"""Repository tools: details, search, languages and listing repositories of an owner."""

from pydantic import StrictBool

import github_client
from models import (
    RepositoryDetails,
    RepositoryLanguages,
    RepositoryRow,
    RepositorySearchResult,
)
from tools.errors import tool_errors


@tool_errors
async def get_repository_details(owner: str, repo: str) -> RepositoryDetails:
    """Get the details of one named repository: description, language, stars, forks, license,
    topics, default branch, owner and last push date. Use it for any question about that
    repository itself, such as how popular it is, what license it uses or when it was last
    updated.

    open_issues_and_prs mixes issues and pull requests. To count issues use
    get_issue_counts.
    """
    return await github_client.get_repository_details(owner, repo)


@tool_errors
async def search_repositories(query: str, sort: str = "best_match", limit: int = 10) -> RepositorySearchResult:
    """Find repositories by words or topic, for example "mcp server language:python". Use it
    only to discover repositories when the user has not named one specific repository.
    Returns total_count and the first `limit` repositories.

    limit: 1 to 30 (default 10)
    sort: best_match (default), stars, forks or updated
    """
    return await github_client.search_repositories(query, sort, limit)


@tool_errors
async def get_repository_languages(owner: str, repo: str) -> RepositoryLanguages:
    """Get the programming languages a repository is written in, biggest first, with bytes of
    code and percent. Use it for "what languages does this repo use?" or "what is its tech
    stack?".
    """
    return await github_client.get_repository_languages(owner, repo)


@tool_errors
async def list_my_repos(limit: int = 30, include_private: StrictBool = False) -> list[RepositoryRow]:
    """List the public repositories of the user of this server (the owner of the GITHUB_TOKEN).
    Use it only for "my repositories". For any other owner use get_repositories.

    limit: 1 to 100 (default 30)
    include_private: keep false unless the user clearly asks for private repositories
    """
    return await github_client.list_my_repos(limit, include_private)


@tool_errors
async def get_repositories(owner: str, limit: int = 30, sort: str = "updated") -> list[RepositoryRow]:
    """List the public repositories of any user or organization. Use it for "what repositories
    does X have?". For the user's own repositories use list_my_repos.

    limit: 1 to 100 (default 30)
    sort: updated (default), created, pushed or name
    """
    return await github_client.get_repositories(owner, limit, sort)


TOOLS = [get_repository_details, search_repositories, get_repository_languages, list_my_repos, get_repositories]
