"""The shape of every tool result, one Pydantic model per kind of answer.

github_client checks each result against these models before it returns it,
and server.py uses them as return types, so MCP clients get a JSON schema for
every tool. Every field is required (a value can still be None), and a field
that is not listed here is an error, so a change in one place can't silently
drift from the other.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class Result(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---- repositories ----

class RepositoryDetails(Result):
    name: str
    description: str | None
    url: str
    language: str | None
    stars: int
    forks: int
    # GitHub adds open pull requests to this number, get_issue_counts has the real issue count
    open_issues_and_prs: int
    license: str | None
    topics: list[str]
    default_branch: str
    created_at: str
    last_pushed_at: str
    archived: bool


class RepositoryRow(Result):
    name: str
    description: str | None
    language: str | None
    stars: int
    private: bool
    fork: bool
    archived: bool
    updated_at: str
    url: str


class RepositorySearchHit(Result):
    full_name: str
    description: str | None
    language: str | None
    stars: int
    forks: int
    archived: bool
    updated_at: str
    url: str


class RepositorySearchResult(Result):
    total_count: int
    repositories: list[RepositorySearchHit]


class LanguageShare(Result):
    language: str
    bytes: int
    percent: float


class RepositoryLanguages(Result):
    repository: str
    total_bytes: int
    languages: list[LanguageShare]


# ---- issues ----

class IssueRow(Result):
    number: int
    title: str
    state: str
    url: str
    author: str | None
    assignees: list[str]
    labels: list[str]
    comments: int
    created_at: str
    updated_at: str
    closed_at: str | None


class OldIssueRow(IssueRow):
    age_days: int


class IssueSearchHit(Result):
    number: int
    title: str
    url: str
    author: str | None
    state: str
    labels: list[str]
    comments: int
    created_at: str
    updated_at: str


class IssueSearchResult(Result):
    total_count: int
    issues: list[IssueSearchHit]


class IssueCounts(Result):
    repository: str
    issues_enabled: bool
    open: int
    closed: int
    total: int


class IssueDetails(Result):
    number: int
    title: str
    state: str
    state_reason: str | None
    url: str
    author: str | None
    labels: list[str]
    assignees: list[str]
    milestone: str | None
    comments: int
    created_at: str
    updated_at: str
    closed_at: str | None
    body: str | None
    body_truncated: bool


# ---- pull requests ----

class PullRequestRow(Result):
    number: int
    title: str
    state: Literal["open", "merged", "closed"]
    draft: bool
    author: str | None
    head: str
    base: str
    labels: list[str]
    created_at: str
    updated_at: str
    closed_at: str | None
    merged_at: str | None
    url: str


class PullRequestDetails(Result):
    number: int
    title: str
    state: Literal["open", "merged", "closed"]
    draft: bool
    url: str
    author: str | None
    head: str
    head_repo: str | None
    base: str
    labels: list[str]
    assignees: list[str]
    requested_reviewers: list[str]
    milestone: str | None
    # None while GitHub is still working it out
    mergeable: bool | None
    mergeable_state: str | None
    merged_by: str | None
    commits: int
    additions: int
    deletions: int
    changed_files: int
    comments: int
    review_comments: int
    created_at: str
    updated_at: str
    closed_at: str | None
    merged_at: str | None
    body: str | None
    body_truncated: bool


class ChangedFile(Result):
    filename: str
    status: str
    additions: int
    deletions: int
    changes: int
    previous_filename: str | None


# ---- commits, branches, code ----

class CommitRow(Result):
    sha: str
    message: str
    author_name: str
    author_login: str | None
    date: str
    url: str


class CommitDetails(Result):
    sha: str
    message: str
    message_truncated: bool
    author_name: str
    author_login: str | None
    date: str
    url: str
    parents: int
    additions: int
    deletions: int
    files_total: int
    files_truncated: bool
    files: list[ChangedFile]


class BranchRow(Result):
    name: str
    protected: bool
    sha: str


class DirectoryEntry(Result):
    name: str
    type: str
    size: int


class FileContent(Result):
    type: Literal["file"]
    path: str
    size: int
    url: str
    content: str
    truncated: bool


class DirectoryListing(Result):
    type: Literal["directory"]
    path: str
    entries: list[DirectoryEntry]
    entry_count: int
    truncated: bool


class CodeHit(Result):
    path: str
    name: str
    url: str


class CodeSearchResult(Result):
    total_count: int
    incomplete_results: bool
    results: list[CodeHit]
