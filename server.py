from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import StrictBool

import github_client
from models import (
    BranchRow,
    ChangedFile,
    CodeSearchResult,
    CommitDetails,
    CommitRow,
    DirectoryListing,
    FileContent,
    IssueCounts,
    IssueDetails,
    IssueRow,
    IssueSearchResult,
    OldIssueRow,
    PullRequestDetails,
    PullRequestRow,
    RepositoryDetails,
    RepositoryLanguages,
    RepositoryRow,
    RepositorySearchResult,
)

mcp = MCPServer("github-intelligence")


@mcp.tool()
def hello(name: str) -> str:
    """Say hello. Only used to check the server is running."""
    return f"Hello, {name}! The GitHub Intelligence server is running."


@mcp.tool()
async def get_repository_details(owner: str, repo: str) -> RepositoryDetails:
    """Get the details of one GitHub repository: description, language,
    stars, forks, license, topics, default branch and last push date.

    open_issues_and_prs is open issues AND open pull requests added together.
    It is NOT the number of issues, use get_issue_counts for that.

    owner: account that owns the repo, e.g. "python"
    repo: repository name, e.g. "cpython"
    """
    try:
        return await github_client.get_repository_details(owner, repo)
    except github_client.GitHubError as exc:
        # only ToolError messages reach the model, other errors get hidden
        raise ToolError(str(exc)) from exc


@mcp.tool()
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
    try:
        return await github_client.search_repositories(query, sort, limit)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
async def get_repository_languages(owner: str, repo: str) -> RepositoryLanguages:
    """Get the programming languages used in a GitHub repository, biggest
    first, each with the number of bytes of code and its share in percent.

    owner: account that owns the repo, e.g. "python"
    repo: repository name, e.g. "cpython"
    """
    try:
        return await github_client.get_repository_languages(owner, repo)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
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
    try:
        return await github_client.list_issues(owner, repo, state, limit)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
async def get_issues_by_label(owner: str, repo: str, label: str, state: str = "open", limit: int = 10) -> list[IssueRow]:
    """List the issues of a GitHub repository that have one label, newest
    first (pull requests are not included).

    owner: account that owns the repo, e.g. "python"
    repo: repository name, e.g. "cpython"
    label: exactly one label name, e.g. "bug" or "good first issue"
    state: open (default), closed or all
    limit: how many issues to return, 1 to 30 (default 10)
    """
    try:
        return await github_client.get_issues_by_label(owner, repo, label, state, limit)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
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
    try:
        return await github_client.get_issues_by_assignee(owner, repo, assignee, state, limit)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
async def get_old_issues(owner: str, repo: str, days: int = 90, limit: int = 10) -> list[OldIssueRow]:
    """List the open issues of a GitHub repository that were created at least
    `days` days ago, the oldest first (pull requests are not included). Each
    issue also has age_days. Use it to find old, forgotten issues.

    owner: account that owns the repo, e.g. "python"
    repo: repository name, e.g. "cpython"
    days: minimum age in days, 1 to 3650 (default 90)
    limit: how many issues to return, 1 to 30 (default 10)
    """
    try:
        return await github_client.get_old_issues(owner, repo, days, limit)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
async def get_commits(owner: str, repo: str, limit: int = 10) -> list[CommitRow]:
    """List the most recent commits of a public GitHub repository, newest first.

    Each commit has a short hash, the first line of its message, the author's
    name, the author's GitHub login (can be null) and the date.

    owner: account that owns the repo, e.g. "python"
    repo: repository name, e.g. "cpython"
    limit: how many commits to return, 1 to 30 (default 10)
    """
    try:
        return await github_client.get_commits(owner, repo, limit)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
async def get_commit_details(owner: str, repo: str, ref: str | None = None, limit: int = 30) -> CommitDetails:
    """Get one commit of a GitHub repository: full message, author, date,
    number of parents (2 or more is a merge), added and deleted lines, and the
    files it changed with status and line counts. The code changes themselves
    are not shown.

    To list recent commits use get_commits.

    owner: account that owns the repo, e.g. "python"
    repo: repository name, e.g. "cpython"
    ref: a commit hash (short or full), branch or tag. Default is the latest commit of the default branch.
    limit: how many changed files to list, 1 to 100 (default 30)
    """
    try:
        return await github_client.get_commit_details(owner, repo, ref, limit)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
async def search_code(owner: str, repo: str, query: str, limit: int = 10) -> CodeSearchResult:
    """Search the code of one GitHub repository for words. Returns total_count
    (all matching files), incomplete_results (true when GitHub gave only part
    of them) and results (the first `limit` files: path, name and link).

    Only the default branch is searched, and it needs a GITHUB_TOKEN. GitHub
    allows few code searches per minute. The filters repo:, org:, user:, is:,
    type: and state: are not allowed in the query, but path:, language: and
    extension: can be used. To read a file found here use get_file_content.

    owner: account that owns the repo, e.g. "python"
    repo: repository name, e.g. "cpython"
    query: the words to look for, e.g. "def main language:python"
    limit: how many files to return, 1 to 30 (default 10)
    """
    try:
        return await github_client.search_code(owner, repo, query, limit)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
async def get_branches(
    owner: str, repo: str, limit: int = 30, search: str | None = None
) -> list[BranchRow]:
    """List the branches of a public GitHub repository, in alphabetical order.

    Each branch has its name, whether it is protected, and the short hash of
    its latest commit. Use search to find branches whose name contains some
    text (not case sensitive), e.g. "login".

    owner: account that owns the repo, e.g. "python"
    repo: repository name, e.g. "cpython"
    limit: how many branches to return, 1 to 100 (default 30)
    search: only return branches whose name contains this text (optional)
    """
    try:
        return await github_client.get_branches(owner, repo, limit, search)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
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
    try:
        return await github_client.search_issues(owner, repo, query, state, limit, sort)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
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
    try:
        return await github_client.list_my_repos(limit, include_private)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
async def get_repositories(owner: str, limit: int = 30, sort: str = "updated") -> list[RepositoryRow]:
    """List the public repositories of any GitHub user or organization.

    Use list_my_repos instead when the user asks about their OWN repositories.

    Each repo has its name, description, language, stars, whether it is a fork
    or archived, the last update date and its link.

    owner: the user or organization name, for example "modelcontextprotocol"
    limit: how many repos to return, 1 to 100 (default 30)
    sort: updated (default), created, pushed or name
    """
    try:
        return await github_client.get_repositories(owner, limit, sort)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
async def get_issue_counts(owner: str, repo: str) -> IssueCounts:
    """Count the issues of a repository: how many are open, how many are closed
    and the total.

    Use this when the user asks HOW MANY issues a repository has. Pull requests
    are NOT counted, they are not issues. If the repository has issues turned
    off, the counts are 0 and issues_enabled is false.

    owner: account that owns the repo, e.g. "modelcontextprotocol"
    repo: repository name, e.g. "python-sdk"
    """
    try:
        return await github_client.get_issue_counts(owner, repo)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
async def get_issue_details(owner: str, repo: str, number: int) -> IssueDetails:
    """Get the full details of ONE issue by its number: title, state, author,
    labels, assignees, milestone, number of comments, dates and the text
    (long text is cut, body_truncated says so).

    A pull request number is refused with a message, it is not an issue.

    owner: account that owns the repo, e.g. "modelcontextprotocol"
    repo: repository name, e.g. "python-sdk"
    number: the issue number, e.g. 4131
    """
    try:
        return await github_client.get_issue_details(owner, repo, number)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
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
    try:
        return await github_client.get_pull_request_details(owner, repo, number)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
async def get_pull_request_files(owner: str, repo: str, number: int, limit: int = 30) -> list[ChangedFile]:
    """List the files changed by one pull request, each with its status
    (added, modified, removed, renamed), added lines, deleted lines and the
    old name for a renamed file. The code changes themselves are not shown.

    owner: account that owns the repo, e.g. "python"
    repo: repository name, e.g. "cpython"
    number: the pull request number, e.g. 123
    limit: how many files to return, 1 to 100 (default 30)
    """
    try:
        return await github_client.get_pull_request_files(owner, repo, number, limit)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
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
    try:
        return await github_client.get_pull_requests(owner, repo, state, limit)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
async def get_file_content(owner: str, repo: str, path: str = "", ref: str | None = None) -> FileContent | DirectoryListing:
    """Read a text file from a repository, or list the files of a folder.

    For a file you get its text (long files are cut, truncated says so) and its
    size in bytes. For a folder you get its entries, each a file or a directory.
    Leave path empty to list the top folder of the repository. Binary files and
    files over 1 MB are refused.

    owner: account that owns the repo, e.g. "modelcontextprotocol"
    repo: repository name, e.g. "python-sdk"
    path: file or folder, e.g. "README.md" or "docs" (default: the top folder)
    ref: branch, tag or commit to read (default: the default branch)
    """
    try:
        return await github_client.get_file_content(owner, repo, path, ref)
    except github_client.GitHubError as exc:
        raise ToolError(str(exc)) from exc


if __name__ == "__main__":
    mcp.run()
