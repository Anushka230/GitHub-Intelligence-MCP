# offline tests, fake GitHub responses

import asyncio

import httpx
import pytest

import github_client

REAL_ASYNC_CLIENT = httpx.AsyncClient


def make_commit(number, **extra):
    commit = {
        "sha": f"{number:07d}" + "abcdef0123456789abcdef0123456789abc"[:33],
        "html_url": f"https://github.com/octo/demo/commit/{number}",
        "commit": {
            "message": f"Fix thing {number}\n\nLonger explanation of the fix.",
            "author": {"name": "Max", "date": "2026-12-14T10:30:00Z"},
        },
        "author": {"login": "maxisbey"},
    }
    commit.update(extra)
    return commit


def use_fake_github(monkeypatch, handler):
    def fake_client(**kwargs):
        return REAL_ASYNC_CLIENT(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(github_client.httpx, "AsyncClient", fake_client)


def run(coro):
    return asyncio.run(coro)


def reply_with(items):
    return lambda request: httpx.Response(200, json=items)


def test_returns_clean_commit_fields(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_commit(1)]))

    result = run(github_client.list_recent_commits("octo", "demo"))

    assert result == [
        {
            "sha": "0000001",
            "message": "Fix thing 1",
            "author_name": "Max",
            "author_login": "maxisbey",
            "date": "2026-12-14T10:30:00Z",
            "url": "https://github.com/octo/demo/commit/1",
        }
    ]


def test_only_first_line_of_message_is_kept(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_commit(1)]))

    result = run(github_client.list_recent_commits("octo", "demo"))

    assert "\n" not in result[0]["message"]


def test_sha_is_shortened_to_seven_characters(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_commit(42)]))

    result = run(github_client.list_recent_commits("octo", "demo"))

    assert len(result[0]["sha"]) == 7


def test_commit_without_github_account_has_no_login(monkeypatch):
    # happens when the commit email is not linked to any GitHub account
    use_fake_github(monkeypatch, reply_with([make_commit(1, author=None)]))

    result = run(github_client.list_recent_commits("octo", "demo"))

    assert result[0]["author_login"] is None
    assert result[0]["author_name"] == "Max"


def test_keeps_the_order_github_sends(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_commit(3), make_commit(2), make_commit(1)]))

    result = run(github_client.list_recent_commits("octo", "demo"))

    assert [c["url"][-1] for c in result] == ["3", "2", "1"]


def test_empty_list_gives_empty_result(monkeypatch):
    use_fake_github(monkeypatch, reply_with([]))

    assert run(github_client.list_recent_commits("octo", "demo")) == []


def test_sends_the_right_request(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=[])

    use_fake_github(monkeypatch, handler)
    run(github_client.list_recent_commits("octo", "demo", limit=7))

    request = seen[0]
    assert request.url.path == "/repos/octo/demo/commits"
    assert request.url.params["per_page"] == "7"


@pytest.mark.parametrize("bad_limit", [0, -1, 31, 1000])
def test_limit_out_of_range_is_rejected(monkeypatch, bad_limit):
    def handler(request):
        raise AssertionError("should not call GitHub for an invalid limit")

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError, match="between 1 and 30"):
        run(github_client.list_recent_commits("octo", "demo", limit=bad_limit))


def test_404_says_not_found(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(404))

    with pytest.raises(github_client.GitHubError, match="octo/missing.*not found"):
        run(github_client.list_recent_commits("octo", "missing"))


def test_empty_repository_gets_a_clear_message(monkeypatch):
    # GitHub answers 409 when a repo has no commits at all
    use_fake_github(monkeypatch, lambda request: httpx.Response(409))

    with pytest.raises(github_client.GitHubError, match="empty"):
        run(github_client.list_recent_commits("octo", "demo"))


def test_rate_limit_is_reported(monkeypatch):
    use_fake_github(
        monkeypatch,
        lambda request: httpx.Response(403, headers={"x-ratelimit-remaining": "0"}),
    )

    with pytest.raises(github_client.GitHubError, match="rate limit"):
        run(github_client.list_recent_commits("octo", "demo"))


def test_network_failure_is_reported(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("no internet")

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError, match="Could not reach GitHub"):
        run(github_client.list_recent_commits("octo", "demo"))
