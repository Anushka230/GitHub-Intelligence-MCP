"""Tests for github_client.get_repo_summary.

No real network calls: httpx.MockTransport answers with fake responses, so the
tests are fast, repeatable and not affected by GitHub's rate limit.
"""

import asyncio

import httpx
import pytest

import github_client

REAL_ASYNC_CLIENT = httpx.AsyncClient

FAKE_REPO = {
    "full_name": "octo/demo",
    "description": "A demo repo",
    "html_url": "https://github.com/octo/demo",
    "language": "Python",
    "stargazers_count": 42,
    "forks_count": 7,
    "open_issues_count": 3,
    "license": {"spdx_id": "MIT"},
    "topics": ["demo"],
    "default_branch": "main",
    "created_at": "2024-01-01T00:00:00Z",
    "pushed_at": "2026-01-01T00:00:00Z",
    "archived": False,
}


def use_fake_github(monkeypatch, handler):
    """Make github_client talk to `handler` instead of the real internet."""

    def fake_client(**kwargs):
        return REAL_ASYNC_CLIENT(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(github_client.httpx, "AsyncClient", fake_client)


def run(coro):
    return asyncio.run(coro)


def test_success_returns_clean_summary(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(200, json=FAKE_REPO))

    result = run(github_client.get_repo_summary("octo", "demo"))

    assert result["name"] == "octo/demo"
    assert result["stars"] == 42
    assert result["license"] == "MIT"
    assert result["archived"] is False


def test_missing_license_becomes_none(monkeypatch):
    repo = {**FAKE_REPO, "license": None}
    use_fake_github(monkeypatch, lambda request: httpx.Response(200, json=repo))

    result = run(github_client.get_repo_summary("octo", "demo"))

    assert result["license"] is None


def test_requests_the_right_url(monkeypatch):
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(200, json=FAKE_REPO)

    use_fake_github(monkeypatch, handler)
    run(github_client.get_repo_summary("octo", "demo"))

    assert seen == ["https://api.github.com/repos/octo/demo"]


def test_404_says_not_found(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(404))

    with pytest.raises(github_client.GitHubError, match="not found"):
        run(github_client.get_repo_summary("octo", "missing"))


def test_403_with_no_requests_left_says_rate_limit(monkeypatch):
    use_fake_github(
        monkeypatch,
        lambda request: httpx.Response(403, headers={"x-ratelimit-remaining": "0"}),
    )

    with pytest.raises(github_client.GitHubError, match="rate limit"):
        run(github_client.get_repo_summary("octo", "demo"))


def test_403_with_requests_left_is_a_plain_refusal(monkeypatch):
    use_fake_github(
        monkeypatch,
        lambda request: httpx.Response(403, headers={"x-ratelimit-remaining": "10"}),
    )

    with pytest.raises(github_client.GitHubError, match="refused"):
        run(github_client.get_repo_summary("octo", "demo"))


def test_429_says_rate_limit(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(429))

    with pytest.raises(github_client.GitHubError, match="rate limit"):
        run(github_client.get_repo_summary("octo", "demo"))


def test_unexpected_status_is_reported(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(500))

    with pytest.raises(github_client.GitHubError, match="500"):
        run(github_client.get_repo_summary("octo", "demo"))


def test_network_failure_is_reported(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("no internet")

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError, match="Could not reach GitHub"):
        run(github_client.get_repo_summary("octo", "demo"))


def test_token_is_sent_when_set(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request.headers.get("authorization"))
        return httpx.Response(200, json=FAKE_REPO)

    monkeypatch.setenv("GITHUB_TOKEN", "abc123")
    use_fake_github(monkeypatch, handler)
    run(github_client.get_repo_summary("octo", "demo"))

    assert seen == ["Bearer abc123"]


def test_no_token_means_no_authorization_header(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request.headers.get("authorization"))
        return httpx.Response(200, json=FAKE_REPO)

    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    use_fake_github(monkeypatch, handler)
    run(github_client.get_repo_summary("octo", "demo"))

    assert seen == [None]
