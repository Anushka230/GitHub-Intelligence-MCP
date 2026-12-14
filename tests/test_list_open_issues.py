"""Tests for github_client.list_open_issues (offline, fake GitHub)."""

import asyncio

import httpx
import pytest

import github_client

REAL_ASYNC_CLIENT = httpx.AsyncClient


def make_issue(number, **extra):
    issue = {
        "number": number,
        "title": f"Issue {number}",
        "html_url": f"https://github.com/octo/demo/issues/{number}",
        "user": {"login": "alice"},
        "labels": [{"name": "bug"}, {"name": "help wanted"}],
        "comments": 2,
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-02T00:00:00Z",
    }
    issue.update(extra)
    return issue


def make_pr(number):
    # GitHub marks pull requests inside the issues list with a "pull_request" key.
    return make_issue(number, pull_request={"url": "https://example.test"})


def use_fake_github(monkeypatch, handler):
    def fake_client(**kwargs):
        return REAL_ASYNC_CLIENT(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(github_client.httpx, "AsyncClient", fake_client)


def run(coro):
    return asyncio.run(coro)


def reply_with(items):
    return lambda request: httpx.Response(200, json=items)


def test_returns_clean_issue_fields(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_issue(5)]))

    result = run(github_client.list_open_issues("octo", "demo"))

    assert result == [
        {
            "number": 5,
            "title": "Issue 5",
            "url": "https://github.com/octo/demo/issues/5",
            "author": "alice",
            "labels": ["bug", "help wanted"],
            "comments": 2,
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-02T00:00:00Z",
        }
    ]


def test_pull_requests_are_left_out(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_pr(1), make_issue(2), make_pr(3)]))

    result = run(github_client.list_open_issues("octo", "demo"))

    assert [issue["number"] for issue in result] == [2]


def test_prs_do_not_crowd_out_issues_within_limit(monkeypatch):
    items = [make_pr(n) for n in range(1, 6)] + [make_issue(n) for n in range(6, 9)]
    use_fake_github(monkeypatch, reply_with(items))

    result = run(github_client.list_open_issues("octo", "demo", limit=2))

    assert [issue["number"] for issue in result] == [6, 7]


def test_limit_caps_the_result(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_issue(n) for n in range(1, 21)]))

    result = run(github_client.list_open_issues("octo", "demo", limit=3))

    assert len(result) == 3


def test_empty_repo_returns_empty_list(monkeypatch):
    use_fake_github(monkeypatch, reply_with([]))

    assert run(github_client.list_open_issues("octo", "demo")) == []


def test_deleted_author_becomes_none(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_issue(1, user=None)]))

    result = run(github_client.list_open_issues("octo", "demo"))

    assert result[0]["author"] is None


def test_sends_the_right_request(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=[])

    use_fake_github(monkeypatch, handler)
    run(github_client.list_open_issues("octo", "demo"))

    request = seen[0]
    assert request.url.path == "/repos/octo/demo/issues"
    assert request.url.params["state"] == "open"
    assert request.url.params["per_page"] == "100"


@pytest.mark.parametrize("bad_limit", [0, -1, 31, 1000])
def test_limit_out_of_range_is_rejected(monkeypatch, bad_limit):
    def handler(request):
        raise AssertionError("should not call GitHub for an invalid limit")

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError, match="between 1 and 30"):
        run(github_client.list_open_issues("octo", "demo", limit=bad_limit))


def test_404_says_not_found(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(404))

    with pytest.raises(github_client.GitHubError, match="octo/missing.*not found"):
        run(github_client.list_open_issues("octo", "missing"))


def test_rate_limit_is_reported(monkeypatch):
    use_fake_github(
        monkeypatch,
        lambda request: httpx.Response(403, headers={"x-ratelimit-remaining": "0"}),
    )

    with pytest.raises(github_client.GitHubError, match="rate limit"):
        run(github_client.list_open_issues("octo", "demo"))


def test_network_failure_is_reported(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("no internet")

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError, match="Could not reach GitHub"):
        run(github_client.list_open_issues("octo", "demo"))
