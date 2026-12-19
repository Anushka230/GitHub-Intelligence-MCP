"""Pull request tools: listing, details and changed files."""

import github_client
from models import ChangedFile, PullRequestDetails, PullRequestRow
from tools.errors import tool_errors


@tool_errors
async def get_pull_requests(owner: str, repo: str, state: str = "open", limit: int = 10) -> list[PullRequestRow]:
    """List the pull requests of a repository, newest first.

    Each pull request has its number, title, state (open, merged or closed
    without merging), whether it is a draft, author, head branch (the changes)
    and base branch (where they would go), labels, dates and link.

    owner: account that owns the repo, e.g. "modelcontextprotocol"
    repo: repository name, e.g. "python-sdk"
    state: open (default), closed (merged and unmerged) or all
    limit: how many to return, 1 to 100 (default 10)
    """
    return await github_client.get_pull_requests(owner, repo, state, limit)


@tool_errors
async def get_pull_request_details(owner: str, repo: str, number: int) -> PullRequestDetails:
    """Get one pull request of a GitHub repository: state (open, merged or
    closed), draft flag, author, head and base branch, labels, assignees,
    requested reviewers, milestone, whether it can be merged, number of
    commits, added and deleted lines, changed files, comment counts, dates
    and the description (cut at 2000 characters).

    To see which files changed use get_pull_request_files. To list pull
    requests use get_pull_requests. For an issue use get_issue_details.

    owner: account that owns the repo, e.g. "python"
    repo: repository name, e.g. "cpython"
    number: the pull request number, e.g. 123
    """
    return await github_client.get_pull_request_details(owner, repo, number)


@tool_errors
async def get_pull_request_files(owner: str, repo: str, number: int, limit: int = 30) -> list[ChangedFile]:
    """List the files changed by one pull request, each with its status
    (added, modified, removed, renamed), added lines, deleted lines and the
    old name for a renamed file. The code changes themselves are not shown.

    owner: account that owns the repo, e.g. "python"
    repo: repository name, e.g. "cpython"
    number: the pull request number, e.g. 123
    limit: how many files to return, 1 to 100 (default 30)
    """
    return await github_client.get_pull_request_files(owner, repo, number, limit)


TOOLS = [get_pull_requests, get_pull_request_details, get_pull_request_files]
