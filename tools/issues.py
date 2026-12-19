"""Issue tools: counts, listing, filtering, details and search. Pull requests are never counted as issues."""

import github_client
from models import (
    IssueCounts,
    IssueDetails,
    IssueRow,
    IssueSearchResult,
    OldIssueRow,
)
from tools.errors import tool_errors


@tool_errors
async def get_issue_counts(owner: str, repo: str) -> IssueCounts:
    """Count the issues of a repository: how many are open, how many are closed
    and the total.

    Use this when the user asks HOW MANY issues a repository has. Pull requests
    are NOT counted, they are not issues. If the repository has issues turned
    off, the counts are 0 and issues_enabled is false.

    owner: account that owns the repo, e.g. "modelcontextprotocol"
    repo: repository name, e.g. "python-sdk"
    """
    return await github_client.get_issue_counts(owner, repo)


@tool_errors
async def list_issues(owner: str, repo: str, state: str = "open", limit: int = 10) -> list[IssueRow]:
    """List the issues of a GitHub repository, newest first (pull requests are
    not included). Each issue has its number, title, state, author, labels,
    comment count and dates.

    To count issues use get_issue_counts, to find issues by words use
    search_issues, to read one issue use get_issue_details.

    owner: account that owns the repo, e.g. "python"
    repo: repository name, e.g. "cpython"
    state: open (default), closed or all
    limit: how many issues to return, 1 to 30 (default 10)
    """
    return await github_client.list_issues(owner, repo, state, limit)


@tool_errors
async def get_issue_details(owner: str, repo: str, number: int) -> IssueDetails:
    """Get the full details of ONE issue by its number: title, state, author,
    labels, assignees, milestone, number of comments, dates and the text
    (long text is cut, body_truncated says so).

    A pull request number is refused with a message, it is not an issue.

    owner: account that owns the repo, e.g. "modelcontextprotocol"
    repo: repository name, e.g. "python-sdk"
    number: the issue number, e.g. 4131
    """
    return await github_client.get_issue_details(owner, repo, number)


@tool_errors
async def search_issues(
    owner: str,
    repo: str,
    query: str,
    state: str = "open",
    limit: int = 10,
    sort: str = "best_match",
) -> IssueSearchResult:
    """Search the issues (not pull requests) of one public GitHub repository.

    Returns total_count (all matches) and issues (the first `limit` of them,
    in the order given by sort). Search is limited to this repository, and
    filters like repo:, org:, user:, is: and state: are not allowed in the
    query text. Filters such as label:bug or author:name can be used.

    owner: account that owns the repo, e.g. "python"
    repo: repository name, e.g. "cpython"
    query: the words to search for, e.g. "timeout" or "label:bug crash"
    state: "open" (default), "closed" or "all"
    limit: how many issues to return, 1 to 30 (default 10)
    sort: "best_match" (default), "newest" (most recently created first)
          or "updated" (most recent activity first). Use "newest" when the
          user asks for the newest or latest issues.
    """
    return await github_client.search_issues(owner, repo, query, state, limit, sort)


@tool_errors
async def get_old_issues(owner: str, repo: str, days: int = 90, limit: int = 10) -> list[OldIssueRow]:
    """List the open issues of a GitHub repository that were created at least
    `days` days ago, the oldest first (pull requests are not included). Each
    issue also has age_days. Use it to find old, forgotten issues.

    owner: account that owns the repo, e.g. "python"
    repo: repository name, e.g. "cpython"
    days: minimum age in days, 1 to 3650 (default 90)
    limit: how many issues to return, 1 to 30 (default 10)
    """
    return await github_client.get_old_issues(owner, repo, days, limit)


@tool_errors
async def get_issues_by_label(owner: str, repo: str, label: str, state: str = "open", limit: int = 10) -> list[IssueRow]:
    """List the issues of a GitHub repository that have one label, newest
    first (pull requests are not included).

    owner: account that owns the repo, e.g. "python"
    repo: repository name, e.g. "cpython"
    label: exactly one label name, e.g. "bug" or "good first issue"
    state: open (default), closed or all
    limit: how many issues to return, 1 to 30 (default 10)
    """
    return await github_client.get_issues_by_label(owner, repo, label, state, limit)


@tool_errors
async def get_issues_by_assignee(
    owner: str, repo: str, assignee: str, state: str = "open", limit: int = 10
) -> list[IssueRow]:
    """List the issues of a GitHub repository that are assigned to one person,
    newest first (pull requests are not included).

    owner: account that owns the repo, e.g. "python"
    repo: repository name, e.g. "cpython"
    assignee: the GitHub username, or "none" for issues nobody is assigned to
    state: open (default), closed or all
    limit: how many issues to return, 1 to 30 (default 10)
    """
    return await github_client.get_issues_by_assignee(owner, repo, assignee, state, limit)


TOOLS = [get_issue_counts, list_issues, get_issue_details, search_issues, get_old_issues, get_issues_by_label, get_issues_by_assignee]
