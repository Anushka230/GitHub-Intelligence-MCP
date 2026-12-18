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
    """Get the details of one GitHub repository: description, language,
    stars, forks, license, topics, default branch and last push date.

    open_issues_and_prs is open issues AND open pull requests added together.
    It is NOT the number of issues, use get_issue_counts for that.

    owner: account that owns the repo, e.g. "python"
    repo: repository name, e.g. "cpython"
    """
    return await github_client.get_repository_details(owner, repo)


@tool_errors
async def search_repositories(query: str, sort: str = "best_match", limit: int = 10) -> RepositorySearchResult:
    """Search public GitHub repositories by words. Returns total_count (all
    matches) and repositories (the first `limit` of them) with full name,
    description, language, stars, forks and last update.

    To list the repositories of one known owner use get_repositories instead.
    Filters like language:python, stars:>1000, topic:mcp or user:name can be
    used in the query. The is: filter is not allowed.

    query: the words to search for, e.g. "mcp server language:python"
    sort: best_match (default), stars, forks or updated
    limit: how many repositories to return, 1 to 30 (default 10)
    """
    return await github_client.search_repositories(query, sort, limit)


@tool_errors
async def get_repository_languages(owner: str, repo: str) -> RepositoryLanguages:
    """Get the programming languages used in a GitHub repository, biggest
    first, each with the number of bytes of code and its share in percent.

    owner: account that owns the repo, e.g. "python"
    repo: repository name, e.g. "cpython"
    """
    return await github_client.get_repository_languages(owner, repo)


@tool_errors
async def list_my_repos(limit: int = 30, include_private: StrictBool = False) -> list[RepositoryRow]:
    """List the GitHub repositories owned by the user of this server (the owner
    of the GITHUB_TOKEN), most recently updated first.

    Only PUBLIC repositories are returned. Never set include_private to true
    unless the user clearly asks for their private repositories.

    Each repo has its name, description, language, stars, whether it is a fork
    or archived, the last update date and its link.

    limit: how many repos to return, 1 to 100 (default 30)
    include_private: false (default) = public repos only, true = also private ones
    """
    return await github_client.list_my_repos(limit, include_private)


@tool_errors
async def get_repositories(owner: str, limit: int = 30, sort: str = "updated") -> list[RepositoryRow]:
    """List the public repositories of any GitHub user or organization.

    Use list_my_repos instead when the user asks about their OWN repositories.

    Each repo has its name, description, language, stars, whether it is a fork
    or archived, the last update date and its link.

    owner: the user or organization name, for example "modelcontextprotocol"
    limit: how many repos to return, 1 to 100 (default 30)
    sort: updated (default), created, pushed or name
    """
    return await github_client.get_repositories(owner, limit, sort)


TOOLS = [get_repository_details, search_repositories, get_repository_languages, list_my_repos, get_repositories]
