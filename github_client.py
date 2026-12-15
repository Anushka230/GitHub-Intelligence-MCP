import os
from pathlib import Path

import httpx
from dotenv import load_dotenv

# read .env from next to this file, so it works from any working folder
load_dotenv(Path(__file__).parent / ".env")

GITHUB_API = "https://api.github.com"
MAX_ISSUES = 30
MAX_COMMITS = 30
MAX_BRANCHES = 100
PER_PAGE = 100
MAX_PAGES = 5


class GitHubError(Exception):
    pass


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


async def _get_json(path: str, owner: str, repo: str, params: dict | None = None):
    url = f"{GITHUB_API}{path}"
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(url, headers=_headers(), params=params)
    except httpx.HTTPError as exc:
        raise GitHubError(f"Could not reach GitHub: {exc.__class__.__name__}") from exc

    if response.status_code == 404:
        raise GitHubError(f"Repository '{owner}/{repo}' was not found.")
    if response.status_code in (403, 429):
        remaining = response.headers.get("x-ratelimit-remaining")
        if remaining == "0" or response.status_code == 429:
            raise GitHubError(
                "GitHub rate limit reached. Wait a while, or set GITHUB_TOKEN."
            )
        raise GitHubError("GitHub refused the request (403).")
    if response.status_code == 409:
        raise GitHubError(f"Repository '{owner}/{repo}' is empty (it has no commits).")
    if response.status_code != 200:
        raise GitHubError(f"GitHub returned an unexpected status: {response.status_code}.")
    return response.json()


async def list_open_issues(owner: str, repo: str, limit: int = 10) -> list[dict]:
    if not 1 <= limit <= MAX_ISSUES:
        raise GitHubError(f"limit must be between 1 and {MAX_ISSUES}.")

    # the issues endpoint also returns pull requests, so keep fetching pages
    # until there are enough real issues, the pages run out, or MAX_PAGES is hit
    issues = []
    for page in range(1, MAX_PAGES + 1):
        items = await _get_json(
            f"/repos/{owner}/{repo}/issues",
            owner,
            repo,
            params={"state": "open", "per_page": PER_PAGE, "page": page},
        )
        issues.extend(item for item in items if "pull_request" not in item)
        if len(issues) >= limit or len(items) < PER_PAGE:
            break

    return [
        {
            "number": issue["number"],
            "title": issue["title"],
            "url": issue["html_url"],
            "author": (issue.get("user") or {}).get("login"),
            "labels": [label["name"] for label in issue.get("labels", [])],
            "comments": issue["comments"],
            "created_at": issue["created_at"],
            "updated_at": issue["updated_at"],
        }
        for issue in issues[:limit]
    ]


async def list_recent_commits(owner: str, repo: str, limit: int = 10) -> list[dict]:
    if not 1 <= limit <= MAX_COMMITS:
        raise GitHubError(f"limit must be between 1 and {MAX_COMMITS}.")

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


async def list_branches(
    owner: str, repo: str, limit: int = 30, search: str | None = None
) -> list[dict]:
    if not 1 <= limit <= MAX_BRANCHES:
        raise GitHubError(f"limit must be between 1 and {MAX_BRANCHES}.")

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


async def get_repo_summary(owner: str, repo: str) -> dict:
    data = await _get_json(f"/repos/{owner}/{repo}", owner, repo)
    license_info = data.get("license") or {}
    return {
        "name": data["full_name"],
        "description": data.get("description"),
        "url": data["html_url"],
        "language": data.get("language"),
        "stars": data["stargazers_count"],
        "forks": data["forks_count"],
        "open_issues": data["open_issues_count"],
        "license": license_info.get("spdx_id"),
        "topics": data.get("topics", []),
        "default_branch": data["default_branch"],
        "created_at": data["created_at"],
        "last_pushed_at": data["pushed_at"],
        "archived": data["archived"],
    }
