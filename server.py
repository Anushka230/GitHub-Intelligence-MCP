from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import StrictBool

import github_client
from tools import register_all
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
register_all(mcp)


@mcp.tool()
def hello(name: str) -> str:
    """Say hello. Only used to check the server is running."""
    return f"Hello, {name}! The GitHub Intelligence server is running."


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
