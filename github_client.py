"""Small helper for talking to the GitHub REST API.

Kept separate from server.py so it can be tested without running the MCP server.
"""

import os

import httpx

GITHUB_API = "https://api.github.com"


class GitHubError(Exception):
    """A problem talking to GitHub, with a message safe to show to the user."""


def _headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "github-intelligence-mcp",
    }
    # Optional: a token raises the rate limit from 60 to 5000 requests/hour.
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


async def get_repo_summary(owner: str, repo: str) -> dict:
    """Fetch basic public details about one repository."""
    url = f"{GITHUB_API}/repos/{owner}/{repo}"
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(url, headers=_headers())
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
    if response.status_code != 200:
        raise GitHubError(f"GitHub returned an unexpected status: {response.status_code}.")

    data = response.json()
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
