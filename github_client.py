import base64
import functools
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import get_type_hints
from urllib.parse import quote

import httpx
from dotenv import load_dotenv
from pydantic import TypeAdapter, ValidationError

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

# read .env from next to this file, so it works from any working folder
load_dotenv(Path(__file__).parent / ".env")

GITHUB_API = "https://api.github.com"
MAX_ISSUES = 30
MAX_COMMITS = 30
MAX_BRANCHES = 100
MAX_SEARCH_RESULTS = 30
MAX_REPOS = 100
MAX_PULLS = 100
MAX_FILE_CHARS = 6000  # a longer file is cut, the small model can't use more
MAX_FILE_BYTES = 1_000_000  # GitHub sends no content for bigger files
MAX_DIR_ENTRIES = 100
MAX_PATH_CHARS = 500
MAX_REF_CHARS = 200
MAX_NAME_CHARS = 100
MAX_LABEL_CHARS = 100
MAX_DAYS = 3650
MAX_QUERY_CHARS = 256  # GitHub refuses longer search text
MAX_PR_FILES = 100
MAX_COMMIT_FILES = 100
MAX_BODY_CHARS = 2000  # longer issue texts are cut, a small model can't use more

# what each sort name adds to the request (best match is GitHub's default)
SEARCH_SORTS = {
    "best_match": {},
    "newest": {"sort": "created", "order": "desc"},
    "updated": {"sort": "updated", "order": "desc"},
}

# what get_repositories can sort by: our name -> (GitHub sort, direction)
REPO_SORTS = {
    "updated": ("updated", "desc"),
    "created": ("created", "desc"),
    "pushed": ("pushed", "desc"),
    "name": ("full_name", "asc"),
}

# what search_repositories can sort by (best match is GitHub's default)
REPO_SEARCH_SORTS = {
    "best_match": {},
    "stars": {"sort": "stars", "order": "desc"},
    "forks": {"sort": "forks", "order": "desc"},
    "updated": {"sort": "updated", "order": "desc"},
}

NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
# branch, tag or commit names: letters, numbers and . _ - /
REF_RE = re.compile(r"^[A-Za-z0-9._/-]+$")
# a filter like repo:x at the start of a word (also with a leading - to negate it)
SCOPE_FILTER_RE = re.compile(r"(?:^|\s)-?(?:repo|org|user|is|type|state):", re.IGNORECASE)
# is:private would show private repos, so any is: filter is refused in repository search
IS_FILTER_RE = re.compile(r"(?:^|\s)-?is:", re.IGNORECASE)
PER_PAGE = 100
MAX_PAGES = 5


class GitHubError(Exception):
    pass


class GitHubNotFound(GitHubError):
    pass


class GitHubGone(GitHubError):
    pass


class GitHubUnprocessable(GitHubError):
    pass


def _typed(function):
    # checks the result against the return type of the function (a model from models.py),
    # so a tool can't return a shape that is not written down there
    adapter = TypeAdapter(get_type_hints(function)["return"])

    @functools.wraps(function)
    async def wrapper(*args, **kwargs):
        result = await function(*args, **kwargs)
        try:
            return adapter.validate_python(result)
        except ValidationError as exc:
            raise GitHubError("GitHub sent data in a form this tool does not know.") from exc

    return wrapper


def _is_plain_name(value) -> bool:
    # fullmatch, because "$" in a pattern also matches before a final newline.
    # "." and ".." are refused because the http library folds them into the path
    # (/repos/../user/issues would become /user/issues).
    return (
        isinstance(value, str)
        and len(value) <= MAX_NAME_CHARS
        and NAME_RE.fullmatch(value) is not None
        and value not in (".", "..")
    )


def _check_names(owner, repo) -> None:
    if not (_is_plain_name(owner) and _is_plain_name(repo)):
        raise GitHubError("owner and repo must be plain names (letters, numbers, - _ .).")


def _check_state(state) -> str:
    # GitHub answers 200 and ignores a state it does not know, so check it here
    state_key = state.strip().lower() if isinstance(state, str) else ""
    if state_key not in ("open", "closed", "all"):
        raise GitHubError("state must be open, closed or all.")
    return state_key


def _check_label(label) -> str:
    # a comma would mean "several labels" to GitHub, so only one label is allowed
    text = label.strip() if isinstance(label, str) else ""
    if not text or len(text) > MAX_LABEL_CHARS or "," in text or not text.isprintable():
        raise GitHubError("label must be one label name (up to 100 characters, no commas).")
    return text


def _check_assignee(assignee) -> str:
    # "none" is a real GitHub value that means "not assigned to anyone"
    if not _is_plain_name(assignee):
        raise GitHubError("assignee must be a GitHub username, or none for issues nobody is assigned to.")
    return assignee


def _check_days(days) -> None:
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= MAX_DAYS:
        raise GitHubError(f"days must be between 1 and {MAX_DAYS}.")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _age_in_days(created_at: str) -> int:
    created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    return (_now() - created).days


def _check_owner(owner) -> None:
    if not _is_plain_name(owner):
        raise GitHubError("owner must be a plain name (letters, numbers, - _ .).")


def _check_limit(limit, maximum: int) -> None:
    # bool is a kind of int in Python, True would otherwise pass as a limit of 1
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= maximum:
        raise GitHubError(f"limit must be between 1 and {maximum}.")


def _headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "github-intelligence-mcp",
    }
    # optional token: 5000 requests/hour instead of 60
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _whole_number(value: str | None) -> int | None:
    # headers are text, anything that is not a plain number above zero is ignored
    if value is not None and value.isascii() and value.isdigit() and int(value) > 0:
        return int(value)
    return None


def _says_secondary_limit(response: httpx.Response) -> bool:
    try:
        text = str(response.json().get("message", "")).lower()
    except (ValueError, AttributeError):
        return False
    # "abuse detection" is the old name GitHub used for the secondary limit
    return "secondary rate limit" in text or "abuse detection" in text


def _limit_error(response: httpx.Response) -> GitHubError:
    # 403 and 429 can mean three different things: the hourly limit is used up (primary),
    # too many requests in a short time (secondary), or a plain refusal
    headers = response.headers
    retry_after = _whole_number(headers.get("retry-after"))
    wait = f"Try again in {retry_after} second{'s' if retry_after != 1 else ''}." if retry_after else None
    token_hint = "" if os.environ.get("GITHUB_TOKEN", "").strip() else " Set GITHUB_TOKEN in .env for a much higher limit."

    if headers.get("x-ratelimit-remaining") == "0":
        text = "GitHub rate limit reached."
        reset = _whole_number(headers.get("x-ratelimit-reset"))
        if reset:
            minutes = max(1, -(-(reset - int(_now().timestamp())) // 60))
            text += f" It resets in about {minutes} minute{'s' if minutes != 1 else ''}."
        return GitHubError(text + token_hint)
    if response.status_code == 429:
        return GitHubError(f"GitHub rate limit reached. {wait or 'Wait a while and try again.'}{token_hint}")
    if retry_after or _says_secondary_limit(response):
        return GitHubError(
            "GitHub's secondary rate limit was hit (too many requests in a short time). "
            f"{wait or 'Try again in a minute or two.'}"
        )
    return GitHubError(
        "GitHub refused the request (403). The token may not have permission for this repository."
    )


async def _get_json(path: str, owner: str = "", repo: str = "", params: dict | None = None):
    url = f"{GITHUB_API}{path}"
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(url, headers=_headers(), params=params)
    except httpx.HTTPError as exc:
        raise GitHubError(f"Could not reach GitHub: {exc.__class__.__name__}") from exc

    if response.status_code == 401:
        raise GitHubError("GitHub rejected the token (401). Check GITHUB_TOKEN in .env.")
    if response.status_code == 404:
        if not owner:
            raise GitHubNotFound("GitHub could not find that (404).")
        if not repo:
            raise GitHubNotFound(f"User or organization '{owner}' was not found.")
        raise GitHubNotFound(f"Repository '{owner}/{repo}' was not found.")
    if response.status_code == 410:
        raise GitHubGone("That item no longer exists (410), it was deleted or moved.")
    if response.status_code in (403, 429):
        raise _limit_error(response)
    if response.status_code == 422:
        raise GitHubUnprocessable(
            "GitHub rejected the request (422). The repository may not exist, "
            "or the search text is invalid."
        )
    if response.status_code == 409:
        raise GitHubError(f"Repository '{owner}/{repo}' is empty (it has no commits).")
    if response.status_code != 200:
        raise GitHubError(f"GitHub returned an unexpected status: {response.status_code}.")
    return response.json()


def _issue_row(issue: dict) -> dict:
    return {
        "number": issue["number"],
        "title": issue["title"],
        "state": issue["state"],
        "url": issue["html_url"],
        "author": (issue.get("user") or {}).get("login"),
        "assignees": [person["login"] for person in issue.get("assignees") or []],
        "labels": [label["name"] for label in issue.get("labels", [])],
        "comments": issue["comments"],
        "created_at": issue["created_at"],
        "updated_at": issue["updated_at"],
        "closed_at": issue.get("closed_at"),
    }


async def _collect_issues(owner: str, repo: str, params: dict, limit: int, stop_at=None) -> list[dict]:
    # the issues endpoint also returns pull requests, so keep fetching pages until
    # there are enough real issues, the pages run out, or MAX_PAGES is hit.
    # stop_at(issue) -> True ends the walk early (used when the list is sorted).
    issues = []
    for page in range(1, MAX_PAGES + 1):
        items = await _get_json(
            f"/repos/{owner}/{repo}/issues",
            owner,
            repo,
            params={**params, "per_page": PER_PAGE, "page": page},
        )
        stopped = False
        for item in items:
            if "pull_request" in item:
                continue
            if stop_at is not None and stop_at(item):
                stopped = True
                break
            issues.append(item)
        if stopped or len(issues) >= limit or len(items) < PER_PAGE:
            break
    return issues[:limit]


@_typed
async def list_issues(owner: str, repo: str, state: str = "open", limit: int = 10) -> list[IssueRow]:
    _check_names(owner, repo)
    state_key = _check_state(state)
    _check_limit(limit, MAX_ISSUES)
    issues = await _collect_issues(owner, repo, {"state": state_key}, limit)
    return [_issue_row(issue) for issue in issues]


@_typed
async def get_issues_by_label(owner: str, repo: str, label: str, state: str = "open", limit: int = 10) -> list[IssueRow]:
    _check_names(owner, repo)
    label_text = _check_label(label)
    state_key = _check_state(state)
    _check_limit(limit, MAX_ISSUES)
    issues = await _collect_issues(owner, repo, {"state": state_key, "labels": label_text}, limit)
    return [_issue_row(issue) for issue in issues]


@_typed
async def get_issues_by_assignee(
    owner: str, repo: str, assignee: str, state: str = "open", limit: int = 10
) -> list[IssueRow]:
    _check_names(owner, repo)
    login = _check_assignee(assignee)
    state_key = _check_state(state)
    _check_limit(limit, MAX_ISSUES)
    issues = await _collect_issues(owner, repo, {"state": state_key, "assignee": login}, limit)
    return [_issue_row(issue) for issue in issues]


@_typed
async def get_old_issues(owner: str, repo: str, days: int = 90, limit: int = 10) -> list[OldIssueRow]:
    _check_names(owner, repo)
    _check_days(days)
    _check_limit(limit, MAX_ISSUES)
    # open issues, oldest first: the walk can stop at the first issue that is too new
    params = {"state": "open", "sort": "created", "direction": "asc"}
    too_new = lambda issue: _age_in_days(issue["created_at"]) < days
    issues = await _collect_issues(owner, repo, params, limit, stop_at=too_new)
    return [{**_issue_row(issue), "age_days": _age_in_days(issue["created_at"])} for issue in issues]


def _repo_row(item: dict) -> dict:
    return {
        "name": item["name"],
        "description": item.get("description"),
        "language": item.get("language"),
        "stars": item["stargazers_count"],
        "private": item["private"],
        "fork": item["fork"],
        "archived": item["archived"],
        "updated_at": item["updated_at"],
        "url": item["html_url"],
    }


async def _collect_repos(path: str, params: dict, limit: int, show_private: bool, owner: str = "") -> list[dict]:
    # walks the pages of a repo list until `limit` repos are found
    found = []

    for page in range(1, MAX_PAGES + 1):
        items = await _get_json(path, owner=owner, params={**params, "per_page": PER_PAGE, "page": page})
        for item in items:
            # second safeguard: even if GitHub sends a private repo, drop it
            if item["private"] and not show_private:
                continue
            found.append(_repo_row(item))
        if len(found) >= limit or len(items) < PER_PAGE:
            break

    return found[:limit]


@_typed
async def list_my_repos(limit: int = 30, include_private: bool = False) -> list[RepositoryRow]:
    _check_limit(limit, MAX_REPOS)
    # "my repos" means the owner of the token, so there has to be one
    if not os.environ.get("GITHUB_TOKEN", "").strip():
        raise GitHubError("list_my_repos needs a GITHUB_TOKEN in the .env file.")

    # only the real True unlocks private repos, not "yes" or "false" typed by a model
    show_private = include_private is True
    params = {
        "visibility": "all" if show_private else "public",
        "affiliation": "owner",
        "sort": "updated",
    }
    return await _collect_repos("/user/repos", params, limit, show_private)


@_typed
async def get_repositories(owner: str, limit: int = 30, sort: str = "updated") -> list[RepositoryRow]:
    _check_owner(owner)
    _check_limit(limit, MAX_REPOS)
    sort_key = sort.strip().lower() if isinstance(sort, str) else ""
    if sort_key not in REPO_SORTS:
        raise GitHubError("sort must be updated, created, pushed or name.")

    github_sort, direction = REPO_SORTS[sort_key]
    params = {"type": "owner", "sort": github_sort, "direction": direction}
    # /users/{name}/repos also works for organizations, and only ever lists public repos
    return await _collect_repos(f"/users/{owner}/repos", params, limit, show_private=False, owner=owner)


@_typed
async def search_repositories(query: str, sort: str = "best_match", limit: int = 10) -> RepositorySearchResult:
    _check_limit(limit, MAX_SEARCH_RESULTS)
    sort_key = sort.strip().lower() if isinstance(sort, str) else ""
    if sort_key not in REPO_SEARCH_SORTS:
        raise GitHubError("sort must be best_match, stars, forks or updated.")
    text = query.strip() if isinstance(query, str) else ""
    if not text:
        raise GitHubError("The search text can't be empty.")
    if len(text) > MAX_QUERY_CHARS:
        raise GitHubError(f"The search text is too long (more than {MAX_QUERY_CHARS} characters).")
    if IS_FILTER_RE.search(text):
        raise GitHubError("The search text can't contain an is: filter, only public repositories are searched.")

    params = {"q": f"{text} is:public", "per_page": limit, **REPO_SEARCH_SORTS[sort_key]}
    data = await _get_json("/search/repositories", params=params)
    return {
        "total_count": data["total_count"],
        "repositories": [
            {
                "full_name": item["full_name"],
                "description": item.get("description"),
                "language": item.get("language"),
                "stars": item["stargazers_count"],
                "forks": item["forks_count"],
                "archived": item["archived"],
                "updated_at": item["updated_at"],
                "url": item["html_url"],
            }
            # second safeguard, like the other repo lists: never show a private repo
            for item in data["items"]
            if not item["private"]
        ],
    }


@_typed
async def get_repository_languages(owner: str, repo: str) -> RepositoryLanguages:
    _check_names(owner, repo)
    data = await _get_json(f"/repos/{owner}/{repo}/languages", owner, repo)
    total = sum(data.values())
    languages = [
        {"language": name, "bytes": size, "percent": round(size * 100 / total, 1)}
        for name, size in sorted(data.items(), key=lambda pair: (-pair[1], pair[0]))
    ]
    return {"repository": f"{owner}/{repo}", "total_bytes": total, "languages": languages}


@_typed
async def search_issues(
    owner: str,
    repo: str,
    query: str,
    state: str = "open",
    limit: int = 10,
    sort: str = "best_match",
) -> IssueSearchResult:
    # owner and repo go straight into the search text, so they must be plain names
    _check_names(owner, repo)
    if state not in ("open", "closed", "all"):
        raise GitHubError("state must be open, closed or all.")
    _check_limit(limit, MAX_SEARCH_RESULTS)
    sort = sort.strip().lower()
    if sort not in SEARCH_SORTS:
        raise GitHubError("sort must be best_match, newest or updated.")
    query = query.strip()
    if not query:
        raise GitHubError("The search text can't be empty.")
    # these filters could move the search to other repos, or to pull requests
    if SCOPE_FILTER_RE.search(query):
        raise GitHubError(
            "The search text can't contain repo:, org:, user:, is:, type: or state: filters."
        )

    parts = [f"repo:{owner}/{repo}", "is:issue"]
    if state != "all":
        parts.append(f"state:{state}")
    parts.append(query)

    params = {"q": " ".join(parts), "per_page": limit}
    params.update(SEARCH_SORTS[sort])
    data = await _get_json("/search/issues", owner, repo, params=params)
    return {
        "total_count": data["total_count"],
        "issues": [
            {
                "number": issue["number"],
                "title": issue["title"],
                "url": issue["html_url"],
                "author": (issue.get("user") or {}).get("login"),
                "state": issue["state"],
                "labels": [label["name"] for label in issue.get("labels", [])],
                "comments": issue["comments"],
                "created_at": issue["created_at"],
                "updated_at": issue["updated_at"],
            }
            for issue in data["items"]
        ],
    }


@_typed
async def get_commits(owner: str, repo: str, limit: int = 10) -> list[CommitRow]:
    _check_names(owner, repo)
    _check_limit(limit, MAX_COMMITS)

    items = await _get_json(
        f"/repos/{owner}/{repo}/commits", owner, repo, params={"per_page": limit}
    )
    return [
        {
            "sha": item["sha"][:7],
            "message": item["commit"]["message"].split("\n")[0],
            "author_name": item["commit"]["author"]["name"],
            # None when the commit email isn't linked to a GitHub account
            "author_login": (item.get("author") or {}).get("login"),
            "date": item["commit"]["author"]["date"],
            "url": item["html_url"],
        }
        for item in items
    ]


@_typed
async def get_commit_details(owner: str, repo: str, ref: str | None = None, limit: int = 30) -> CommitDetails:
    _check_names(owner, repo)
    ref = _clean_ref(ref) or "HEAD"
    _check_limit(limit, MAX_COMMIT_FILES)
    # the ref only has letters, numbers and . _ - / (and no ".."), so it is safe in the path
    commit = await _get_or_explain(
        f"/repos/{owner}/{repo}/commits/{ref}",
        owner,
        repo,
        missing=f"Commit '{ref}' was not found in {owner}/{repo}.",
        # a hash that does not exist gets a 422 and not a 404
        unprocessable=f"Commit '{ref}' was not found in {owner}/{repo}.",
    )
    message, truncated = _cut_text(commit["commit"]["message"])
    files = commit.get("files") or []
    stats = commit.get("stats") or {}
    return {
        "sha": commit["sha"],
        "message": message,
        "message_truncated": truncated,
        "author_name": commit["commit"]["author"]["name"],
        # None when the commit email isn't linked to a GitHub account
        "author_login": (commit.get("author") or {}).get("login"),
        "date": commit["commit"]["author"]["date"],
        "url": commit["html_url"],
        # more than one parent means a merge commit
        "parents": len(commit.get("parents") or []),
        "additions": stats.get("additions", 0),
        "deletions": stats.get("deletions", 0),
        "files_total": len(files),
        "files_truncated": len(files) > limit,
        "files": [_changed_file_row(item) for item in files[:limit]],
    }


@_typed
async def search_code(owner: str, repo: str, query: str, limit: int = 10) -> CodeSearchResult:
    _check_names(owner, repo)
    _check_limit(limit, MAX_SEARCH_RESULTS)
    text = query.strip() if isinstance(query, str) else ""
    if not text:
        raise GitHubError("The search text can't be empty.")
    # these filters could move the search to other repos
    if SCOPE_FILTER_RE.search(text):
        raise GitHubError("The search text can't contain repo:, org:, user:, is:, type: or state: filters.")
    full_query = f"{text} repo:{owner}/{repo}"
    if len(full_query) > MAX_QUERY_CHARS:
        raise GitHubError(f"The search text is too long (more than {MAX_QUERY_CHARS} characters with the repository).")
    # GitHub only answers code searches for signed-in requests
    if not os.environ.get("GITHUB_TOKEN", "").strip():
        raise GitHubError("search_code needs a GITHUB_TOKEN in the .env file.")

    data = await _get_json(
        "/search/code", owner, repo, params={"q": full_query, "per_page": limit}
    )
    return {
        "total_count": data["total_count"],
        "incomplete_results": data.get("incomplete_results", False),
        "results": [
            {"path": item["path"], "name": item["name"], "url": item["html_url"]}
            for item in data["items"]
        ],
    }


@_typed
async def get_branches(
    owner: str, repo: str, limit: int = 30, search: str | None = None
) -> list[BranchRow]:
    _check_names(owner, repo)
    _check_limit(limit, MAX_BRANCHES)

    # an empty string is inside every name, so no search means no filter
    wanted = (search or "").strip().lower()
    found = []

    # GitHub lists branches by name, so a match can be on any page
    for page in range(1, MAX_PAGES + 1):
        items = await _get_json(
            f"/repos/{owner}/{repo}/branches",
            owner,
            repo,
            params={"per_page": PER_PAGE, "page": page},
        )
        for item in items:
            if wanted in item["name"].lower():
                found.append(
                    {
                        "name": item["name"],
                        "protected": item["protected"],
                        "sha": item["commit"]["sha"][:7],
                    }
                )
        if len(found) >= limit or len(items) < PER_PAGE:
            break

    return found[:limit]


@_typed
async def get_repository_details(owner: str, repo: str) -> RepositoryDetails:
    _check_names(owner, repo)
    data = await _get_json(f"/repos/{owner}/{repo}", owner, repo)
    license_info = data.get("license") or {}
    return {
        "name": data["full_name"],
        "description": data.get("description"),
        "url": data["html_url"],
        "language": data.get("language"),
        "stars": data["stargazers_count"],
        "forks": data["forks_count"],
        # GitHub counts open pull requests in this number, get_issue_counts has the real issue count
        "open_issues_and_prs": data["open_issues_count"],
        "license": license_info.get("spdx_id"),
        "topics": data.get("topics", []),
        "default_branch": data["default_branch"],
        "created_at": data["created_at"],
        "last_pushed_at": data["pushed_at"],
        "archived": data["archived"],
    }


async def _count_issues(owner: str, repo: str, state: str) -> int:
    # "is:issue" leaves pull requests out, GitHub counts them as issues otherwise.
    # per_page=1 because only the total is needed, not the issues themselves.
    data = await _get_json(
        "/search/issues",
        owner,
        repo,
        params={"q": f"repo:{owner}/{repo} is:issue state:{state}", "per_page": 1},
    )
    # a search that timed out can return a partial total, better an error than a wrong number
    if data.get("incomplete_results"):
        raise GitHubError("GitHub's search did not finish. Try again in a moment.")
    return data["total_count"]


@_typed
async def get_issue_counts(owner: str, repo: str) -> IssueCounts:
    # owner and repo go straight into the search text, so they must be plain names
    _check_names(owner, repo)

    # look the repo up first: gives a clear "not found", and says if issues are turned off.
    # Its open_issues_count is not used, it counts pull requests too.
    info = await _get_json(f"/repos/{owner}/{repo}", owner, repo)
    if not info.get("has_issues", True):
        return {"repository": f"{owner}/{repo}", "issues_enabled": False, "open": 0, "closed": 0, "total": 0}

    open_count = await _count_issues(owner, repo, "open")
    closed_count = await _count_issues(owner, repo, "closed")
    return {
        "repository": f"{owner}/{repo}",
        "issues_enabled": True,
        "open": open_count,
        "closed": closed_count,
        "total": open_count + closed_count,
    }


def _check_number(number) -> None:
    # bool is a kind of int in Python, True would otherwise pass as number 1
    if not isinstance(number, int) or isinstance(number, bool) or number < 1:
        raise GitHubError("number must be a whole number of 1 or more.")


def _cut_text(text: str | None) -> tuple[str | None, bool]:
    # long texts are cut, a small model can't use more
    if text is not None and len(text) > MAX_BODY_CHARS:
        return text[:MAX_BODY_CHARS], True
    return text, False


async def _get_or_explain(
    path: str,
    owner: str,
    repo: str,
    missing: str,
    gone: str | None = None,
    params: dict | None = None,
    unprocessable: str | None = None,
):
    # GitHub answers 404 for a missing item and for a missing repo, so look which one it is
    try:
        return await _get_json(path, owner, repo, params=params)
    except GitHubNotFound:
        await _get_json(f"/repos/{owner}/{repo}", owner, repo)
        raise GitHubError(missing) from None
    except GitHubGone:
        if gone is None:
            raise
        raise GitHubError(gone) from None
    except GitHubUnprocessable:
        if unprocessable is None:
            raise
        raise GitHubError(unprocessable) from None


@_typed
async def get_issue_details(owner: str, repo: str, number: int) -> IssueDetails:
    _check_names(owner, repo)
    _check_number(number)

    issue = await _get_or_explain(
        f"/repos/{owner}/{repo}/issues/{number}",
        owner,
        repo,
        missing=f"Issue #{number} was not found in {owner}/{repo}.",
        gone=f"Issue #{number} in {owner}/{repo} was deleted or moved.",
    )

    # this endpoint also answers for pull requests, they have a pull_request key
    if "pull_request" in issue:
        raise GitHubError(f"#{number} in {owner}/{repo} is a pull request, not an issue.")

    body, truncated = _cut_text(issue.get("body"))

    return {
        "number": issue["number"],
        "title": issue["title"],
        "state": issue["state"],
        "state_reason": issue.get("state_reason"),
        "url": issue["html_url"],
        "author": (issue.get("user") or {}).get("login"),
        "labels": [label["name"] for label in issue.get("labels", [])],
        "assignees": [person["login"] for person in issue.get("assignees", [])],
        "milestone": (issue.get("milestone") or {}).get("title"),
        "comments": issue["comments"],
        "created_at": issue["created_at"],
        "updated_at": issue["updated_at"],
        "closed_at": issue.get("closed_at"),
        "body": body,
        "body_truncated": truncated,
    }


def _pull_request_state(pr: dict) -> str:
    # GitHub only says open or closed, a closed one that was merged has a merged_at date
    if pr["state"] == "open":
        return "open"
    return "merged" if pr.get("merged_at") else "closed"


@_typed
async def get_pull_requests(owner: str, repo: str, state: str = "open", limit: int = 10) -> list[PullRequestRow]:
    _check_names(owner, repo)
    # GitHub answers 200 and ignores a state it does not know, so check it here
    state_key = state.strip().lower() if isinstance(state, str) else ""
    if state_key not in ("open", "closed", "all"):
        raise GitHubError("state must be open, closed or all.")
    _check_limit(limit, MAX_PULLS)

    # nothing is filtered out of this list, so one page of `limit` items is enough
    items = await _get_json(
        f"/repos/{owner}/{repo}/pulls",
        owner,
        repo,
        params={"state": state_key, "sort": "created", "direction": "desc", "per_page": limit, "page": 1},
    )

    return [
        {
            "number": pr["number"],
            "title": pr["title"],
            "state": _pull_request_state(pr),
            "draft": pr.get("draft", False),
            "author": (pr.get("user") or {}).get("login"),
            "head": pr["head"]["ref"],
            "base": pr["base"]["ref"],
            "labels": [label["name"] for label in pr.get("labels", [])],
            "created_at": pr["created_at"],
            "updated_at": pr["updated_at"],
            "closed_at": pr.get("closed_at"),
            "merged_at": pr.get("merged_at"),
            "url": pr["html_url"],
        }
        for pr in items[:limit]
    ]


def _changed_file_row(item: dict) -> dict:
    # the diff text (patch) is left out on purpose, it is large and the small model can't use it
    return {
        "filename": item["filename"],
        "status": item["status"],
        "additions": item["additions"],
        "deletions": item["deletions"],
        "changes": item["changes"],
        "previous_filename": item.get("previous_filename"),
    }


@_typed
async def get_pull_request_details(owner: str, repo: str, number: int) -> PullRequestDetails:
    _check_names(owner, repo)
    _check_number(number)
    pr = await _get_or_explain(
        f"/repos/{owner}/{repo}/pulls/{number}",
        owner,
        repo,
        missing=(
            f"Pull request #{number} was not found in {owner}/{repo}. "
            "If it is an issue, use get_issue_details."
        ),
    )
    body, truncated = _cut_text(pr.get("body"))
    return {
        "number": pr["number"],
        "title": pr["title"],
        "state": _pull_request_state(pr),
        "draft": pr.get("draft", False),
        "url": pr["html_url"],
        "author": (pr.get("user") or {}).get("login"),
        "head": pr["head"]["ref"],
        # a pull request from a deleted fork has no head repository
        "head_repo": (pr["head"].get("repo") or {}).get("full_name"),
        "base": pr["base"]["ref"],
        "labels": [label["name"] for label in pr.get("labels", [])],
        "assignees": [person["login"] for person in pr.get("assignees", [])],
        "requested_reviewers": [person["login"] for person in pr.get("requested_reviewers", [])],
        "milestone": (pr.get("milestone") or {}).get("title"),
        # null while GitHub is still working it out
        "mergeable": pr.get("mergeable"),
        "mergeable_state": pr.get("mergeable_state"),
        "merged_by": (pr.get("merged_by") or {}).get("login"),
        "commits": pr["commits"],
        "additions": pr["additions"],
        "deletions": pr["deletions"],
        "changed_files": pr["changed_files"],
        "comments": pr["comments"],
        "review_comments": pr["review_comments"],
        "created_at": pr["created_at"],
        "updated_at": pr["updated_at"],
        "closed_at": pr.get("closed_at"),
        "merged_at": pr.get("merged_at"),
        "body": body,
        "body_truncated": truncated,
    }


@_typed
async def get_pull_request_files(owner: str, repo: str, number: int, limit: int = 30) -> list[ChangedFile]:
    _check_names(owner, repo)
    _check_number(number)
    _check_limit(limit, MAX_PR_FILES)
    # nothing is filtered out of this list, so one page of `limit` items is enough
    items = await _get_or_explain(
        f"/repos/{owner}/{repo}/pulls/{number}/files",
        owner,
        repo,
        missing=f"Pull request #{number} was not found in {owner}/{repo}.",
        params={"per_page": limit, "page": 1},
    )
    return [_changed_file_row(item) for item in items[:limit]]


def _clean_path(path) -> str:
    # the path goes into the url, so refuse anything that could point somewhere else
    if not isinstance(path, str):
        raise GitHubError("path must be text, for example src/app.py (empty means the top folder).")
    path = path.strip("/")
    if len(path) > MAX_PATH_CHARS:
        raise GitHubError(f"path is too long (more than {MAX_PATH_CHARS} characters).")
    if any(ord(char) < 32 or char in "\\\x7f" for char in path):
        raise GitHubError("path can't contain backslashes or control characters.")
    if path and any(part in ("", ".", "..") for part in path.split("/")):
        raise GitHubError("path can't contain '..', '.' or empty parts like //.")
    return path


def _clean_ref(ref) -> str | None:
    if ref is None or ref == "":
        return None
    if not isinstance(ref, str) or len(ref) > MAX_REF_CHARS or ".." in ref or REF_RE.fullmatch(ref) is None:
        raise GitHubError("ref must be a branch, tag or commit name (letters, numbers, . _ - /).")
    return ref


def _file_result(data: dict, path: str) -> dict:
    size = data["size"]
    if size > MAX_FILE_BYTES:
        raise GitHubError(f"'{path}' is too large ({size} bytes), the limit is {MAX_FILE_BYTES} bytes.")
    if data.get("encoding") != "base64":
        raise GitHubError(f"GitHub sent '{path}' with an unsupported encoding: {data.get('encoding')}.")

    raw = base64.b64decode(data["content"])
    if b"\x00" in raw:
        raise GitHubError(f"'{path}' looks like a binary file ({size} bytes), only text files can be read.")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise GitHubError(f"'{path}' is not UTF-8 text, so it can't be shown.") from None

    return {
        "type": "file",
        "path": data["path"],
        "size": size,
        "url": data["html_url"],
        "content": text[:MAX_FILE_CHARS],
        "truncated": len(text) > MAX_FILE_CHARS,
    }


def _directory_result(items: list, path: str) -> dict:
    kinds = {"file": "file", "dir": "directory"}
    return {
        "type": "directory",
        "path": path,
        "entries": [
            {"name": item["name"], "type": kinds.get(item["type"], item["type"]), "size": item.get("size", 0)}
            for item in items[:MAX_DIR_ENTRIES]
        ],
        "entry_count": len(items),
        "truncated": len(items) > MAX_DIR_ENTRIES,
    }


@_typed
async def get_file_content(owner: str, repo: str, path: str = "", ref: str | None = None) -> FileContent | DirectoryListing:
    _check_names(owner, repo)
    path = _clean_path(path)
    ref = _clean_ref(ref)

    url = f"/repos/{owner}/{repo}/contents"
    if path:
        url += "/" + quote(path, safe="/")

    try:
        data = await _get_json(url, owner, repo, params={"ref": ref} if ref else None)
    except GitHubNotFound:
        # GitHub answers 404 for a missing repo, path or branch, look which one it is
        await _get_json(f"/repos/{owner}/{repo}", owner, repo)
        where = f"'{path}' was not found in {owner}/{repo}" if path else f"Nothing was found at the top of {owner}/{repo}"
        if ref:
            raise GitHubError(
                f"Path {where} at '{ref}'. The path or the branch, tag or commit name may be wrong."
            ) from None
        raise GitHubError(f"Path {where}." if path else f"{where} (is the repository empty?).") from None

    if isinstance(data, list):
        return _directory_result(data, path)
    if data.get("type") == "file":
        return _file_result(data, path)
    if data.get("type") == "symlink":
        raise GitHubError(f"'{path}' is a symlink to '{data.get('target')}', not a file.")
    if data.get("type") == "submodule":
        raise GitHubError(f"'{path}' is a submodule (another repository), not a file.")
    raise GitHubError(f"'{path}' is a {data.get('type')}, which this tool can't read.")
