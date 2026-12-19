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
    """Count the issues of a repository: open, closed and total. Use it for "how many issues
    does this repo have?". Pull requests are not issues and are not counted.
    """
    return await github_client.get_issue_counts(owner, repo)


@tool_errors
async def list_issues(owner: str, repo: str, state: str = "open", limit: int = 10) -> list[IssueRow]:
    """List the issues of a repository, newest first, without pull requests. Use it for "show
    the latest issues". To count issues use get_issue_counts, to look for words use
    search_issues.

    state: open (default), closed or all
    limit: 1 to 30 (default 10)
    """
    return await github_client.list_issues(owner, repo, state, limit)


@tool_errors
async def get_issue_details(owner: str, repo: str, number: int) -> IssueDetails:
    """Get one issue by its number: title, state, author, labels, assignees, comments, dates
    and text. Use it for "show issue 42". A pull request number is refused.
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
    """Search the issues of one repository for words or a phrase in their text, for example
    "timeout" or "crash on startup". Use it only when the user gives words to look for. To
    filter by label use get_issues_by_label, by person use get_issues_by_assignee, by age
    use get_old_issues. Returns total_count and the first `limit` issues. The filters repo:,
    org:, user:, is: and state: are not allowed.

    state: open (default), closed or all
    limit: 1 to 30 (default 10)
    sort: best_match (default), newest or updated. Use newest for the latest matches.
    """
    return await github_client.search_issues(owner, repo, query, state, limit, sort)


@tool_errors
async def get_old_issues(owner: str, repo: str, days: int = 90, limit: int = 10) -> list[OldIssueRow]:
    """List the open issues that have been open for a long time: created at least `days` days
    ago, oldest first. Use it for old, stale or forgotten issues, or "open for more than a
    year" (a year is 365 days).

    days: 1 to 3650 (default 90)
    limit: 1 to 30 (default 10)
    """
    return await github_client.get_old_issues(owner, repo, days, limit)


@tool_errors
async def get_issues_by_label(owner: str, repo: str, label: str, state: str = "open", limit: int = 10) -> list[IssueRow]:
    """List the issues that have one label, for example "bug" or "good first issue". Use it for
    issues labeled, tagged or marked with a given label.

    state: open (default), closed or all
    limit: 1 to 30 (default 10)
    """
    return await github_client.get_issues_by_label(owner, repo, label, state, limit)


@tool_errors
async def get_issues_by_assignee(
    owner: str, repo: str, assignee: str, state: str = "open", limit: int = 10
) -> list[IssueRow]:
    """List the issues assigned to one person (GitHub username), or "none" for issues nobody
    has. Use it for "issues assigned to X", "what is X working on", "which issues is X
    responsible for" and for unassigned issues.

    state: open (default), closed or all
    limit: 1 to 30 (default 10)
    """
    return await github_client.get_issues_by_assignee(owner, repo, assignee, state, limit)


TOOLS = [get_issue_counts, list_issues, get_issue_details, search_issues, get_old_issues, get_issues_by_label, get_issues_by_assignee]
