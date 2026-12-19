"""Code and activity tools: commits, branches, file content and code search."""

import github_client
from models import (
    BranchRow,
    CodeSearchResult,
    CommitDetails,
    CommitRow,
    DirectoryListing,
    FileContent,
)
from tools.errors import tool_errors


@tool_errors
async def get_commits(owner: str, repo: str, limit: int = 10) -> list[CommitRow]:
    """List the most recent commits of a repository, newest first, with short hash, message,
    author and date. Use it for "show the latest commits".

    limit: 1 to 30 (default 10)
    """
    return await github_client.get_commits(owner, repo, limit)


@tool_errors
async def get_commit_details(owner: str, repo: str, ref: str | None = None, limit: int = 30) -> CommitDetails:
    """Get one commit: full message, author, date, added and deleted lines and the files it
    changed. Use it for "what did commit abc1234 change?". To list recent commits use
    get_commits.

    ref: commit hash, branch or tag (default: the latest commit of the default branch)
    limit: how many changed files to list, 1 to 100 (default 30)
    """
    return await github_client.get_commit_details(owner, repo, ref, limit)


@tool_errors
async def get_branches(
    owner: str, repo: str, limit: int = 30, search: str | None = None
) -> list[BranchRow]:
    """List the branches of a repository in alphabetical order, with the protected flag and the
    latest commit. Use it for "which branches exist?".

    search: only branches whose name contains this text (optional)
    limit: 1 to 100 (default 30)
    """
    return await github_client.get_branches(owner, repo, limit, search)


@tool_errors
async def get_file_content(owner: str, repo: str, path: str = "", ref: str | None = None) -> FileContent | DirectoryListing:
    """Read a text file of a repository, or list the files of a folder. Use it for "show the
    README" or "what is in the docs folder". Long files are cut, binary files and files over
    1 MB are refused.

    path: file or folder (empty = the top folder)
    ref: branch, tag or commit (default: the default branch)
    """
    return await github_client.get_file_content(owner, repo, path, ref)


@tool_errors
async def search_code(owner: str, repo: str, query: str, limit: int = 10) -> CodeSearchResult:
    """Search the code of one repository for words, for example "def main language:python". Use
    it for "where is X used in the code?". It returns the matching files, not the lines, so
    read one with get_file_content. Needs a GITHUB_TOKEN and only searches the default
    branch.

    limit: 1 to 30 (default 10)
    """
    return await github_client.search_code(owner, repo, query, limit)


TOOLS = [get_commits, get_commit_details, get_branches, get_file_content, search_code]
