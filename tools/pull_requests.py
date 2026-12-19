"""Pull request tools: listing, details and changed files."""

import github_client
from models import ChangedFile, PullRequestDetails, PullRequestRow
from tools.errors import tool_errors


@tool_errors
async def get_pull_requests(owner: str, repo: str, state: str = "open", limit: int = 10) -> list[PullRequestRow]:
    """List the pull requests of a repository, newest first, with state (open, merged or
    closed), draft flag, author and branches. Use it for "are there open pull requests?".

    state: open (default), closed (merged and unmerged) or all
    limit: 1 to 100 (default 10)
    """
    return await github_client.get_pull_requests(owner, repo, state, limit)


@tool_errors
async def get_pull_request_details(owner: str, repo: str, number: int) -> PullRequestDetails:
    """Get one pull request by its number: state, author, branches, reviewers, whether it can
    be merged, commits, added and deleted lines, changed files and description. Use it for
    "tell me about PR 123". For its file list use get_pull_request_files.
    """
    return await github_client.get_pull_request_details(owner, repo, number)


@tool_errors
async def get_pull_request_files(owner: str, repo: str, number: int, limit: int = 30) -> list[ChangedFile]:
    """List the files changed by one pull request, with status and added and deleted lines. Use
    it for "which files did PR 123 change?".

    limit: 1 to 100 (default 30)
    """
    return await github_client.get_pull_request_files(owner, repo, number, limit)


TOOLS = [get_pull_requests, get_pull_request_details, get_pull_request_files]
