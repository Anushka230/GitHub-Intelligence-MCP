# offline tests, fake GitHub responses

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
        "state": "open",
        "labels": [{"name": "bug"}],
        "comments": 4,
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-02T00:00:00Z",
    }
    issue.update(extra)
    return issue


def use_fake_github(monkeypatch, handler):
    def fake_client(**kwargs):
        return REAL_ASYNC_CLIENT(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(github_client.httpx, "AsyncClient", fake_client)


def run(coro):
    return asyncio.run(coro)


def reply_with(items, total=None):
    body = {"total_count": len(items) if total is None else total, "items": items}
    return lambda request: httpx.Response(200, json=body)


def capture_request(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"total_count": 0, "items": []})

    use_fake_github(monkeypatch, handler)
    return seen


def forbid_network(monkeypatch):
    def handler(request):
        raise AssertionError("should not call GitHub for invalid input")

    use_fake_github(monkeypatch, handler)


def test_returns_total_and_clean_issue_fields(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_issue(5)], total=25))

    result = run(github_client.search_issues("octo", "demo", "timeout"))

    assert result == {
        "total_count": 25,
        "issues": [
            {
                "number": 5,
                "title": "Issue 5",
                "url": "https://github.com/octo/demo/issues/5",
                "author": "alice",
                "state": "open",
                "labels": ["bug"],
                "comments": 4,
                "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-02T00:00:00Z",
            }
        ],
    }


def test_no_results(monkeypatch):
    use_fake_github(monkeypatch, reply_with([]))

    assert run(github_client.search_issues("octo", "demo", "zzz")) == {
        "total_count": 0,
        "issues": [],
    }


def test_deleted_author_becomes_none(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_issue(1, user=None)]))

    result = run(github_client.search_issues("octo", "demo", "x"))

    assert result["issues"][0]["author"] is None


def test_query_is_limited_to_the_repo_and_to_issues(monkeypatch):
    seen = capture_request(monkeypatch)
    run(github_client.search_issues("octo", "demo", "timeout"))

    request = seen[0]
    assert request.url.path == "/search/issues"
    q = request.url.params["q"]
    assert "repo:octo/demo" in q
    assert "is:issue" in q
    assert "state:open" in q
    assert "timeout" in q


def test_state_closed(monkeypatch):
    seen = capture_request(monkeypatch)
    run(github_client.search_issues("octo", "demo", "timeout", state="closed"))

    assert "state:closed" in seen[0].url.params["q"]


def test_state_all_adds_no_state_filter(monkeypatch):
    seen = capture_request(monkeypatch)
    run(github_client.search_issues("octo", "demo", "timeout", state="all"))

    assert "state:" not in seen[0].url.params["q"]


def test_limit_becomes_per_page(monkeypatch):
    seen = capture_request(monkeypatch)
    run(github_client.search_issues("octo", "demo", "timeout", limit=7))

    assert seen[0].url.params["per_page"] == "7"


def test_label_filter_is_allowed(monkeypatch):
    seen = capture_request(monkeypatch)
    run(github_client.search_issues("octo", "demo", "label:bug timeout"))

    assert "label:bug timeout" in seen[0].url.params["q"]


@pytest.mark.parametrize("query", ["", "   "])
def test_empty_query_is_rejected(monkeypatch, query):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="search text"):
        run(github_client.search_issues("octo", "demo", query))


@pytest.mark.parametrize(
    "query",
    [
        "repo:someone/else",
        "timeout REPO:someone/else",
        "org:microsoft bug",
        "user:torvalds bug",
        "is:pr bug",
        "type:pr bug",
    ],
)
def test_filters_that_change_the_scope_are_rejected(monkeypatch, query):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="repo:"):
        run(github_client.search_issues("octo", "demo", query))


@pytest.mark.parametrize(
    "owner, repo",
    [("oc to", "demo"), ("octo", "de mo"), ("octo/x", "demo"), ("octo", "demo:x"), ("", "demo"), ("octo", "")],
)
def test_owner_and_repo_must_look_like_names(monkeypatch, owner, repo):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="owner and repo"):
        run(github_client.search_issues(owner, repo, "timeout"))


def test_normal_names_with_dots_dashes_underscores_are_fine(monkeypatch):
    seen = capture_request(monkeypatch)
    run(github_client.search_issues("my-org_1", "repo.name-2", "timeout"))

    assert "repo:my-org_1/repo.name-2" in seen[0].url.params["q"]


def test_bad_state_is_rejected(monkeypatch):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="state must be"):
        run(github_client.search_issues("octo", "demo", "timeout", state="merged"))


@pytest.mark.parametrize("bad_limit", [0, -1, 31, 1000])
def test_limit_out_of_range_is_rejected(monkeypatch, bad_limit):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="between 1 and 30"):
        run(github_client.search_issues("octo", "demo", "timeout", limit=bad_limit))


def test_422_says_repo_or_text_may_be_wrong(monkeypatch):
    # GitHub answers 422 when the repo doesn't exist or the search text is invalid
    use_fake_github(monkeypatch, lambda request: httpx.Response(422))

    with pytest.raises(github_client.GitHubError, match="422.*repository|repository.*422"):
        run(github_client.search_issues("octo", "missing", "timeout"))


def test_rate_limit_is_reported(monkeypatch):
    use_fake_github(
        monkeypatch,
        lambda request: httpx.Response(403, headers={"x-ratelimit-remaining": "0"}),
    )

    with pytest.raises(github_client.GitHubError, match="rate limit"):
        run(github_client.search_issues("octo", "demo", "timeout"))


def test_network_failure_is_reported(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("no internet")

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError, match="Could not reach GitHub"):
        run(github_client.search_issues("octo", "demo", "timeout"))


# ---- sort ----

def test_default_sort_sends_no_sort_parameters(monkeypatch):
    seen = capture_request(monkeypatch)
    run(github_client.search_issues("octo", "demo", "timeout"))

    params = seen[0].url.params
    assert "sort" not in params
    assert "order" not in params


def test_best_match_sends_no_sort_parameters(monkeypatch):
    seen = capture_request(monkeypatch)
    run(github_client.search_issues("octo", "demo", "timeout", sort="best_match"))

    assert "sort" not in seen[0].url.params


def test_newest_sorts_by_creation_date_descending(monkeypatch):
    seen = capture_request(monkeypatch)
    run(github_client.search_issues("octo", "demo", "timeout", sort="newest"))

    params = seen[0].url.params
    assert params["sort"] == "created"
    assert params["order"] == "desc"


def test_updated_sorts_by_last_activity_descending(monkeypatch):
    seen = capture_request(monkeypatch)
    run(github_client.search_issues("octo", "demo", "timeout", sort="updated"))

    params = seen[0].url.params
    assert params["sort"] == "updated"
    assert params["order"] == "desc"


def test_sort_ignores_capitals_and_spaces(monkeypatch):
    seen = capture_request(monkeypatch)
    run(github_client.search_issues("octo", "demo", "timeout", sort=" Newest "))

    assert seen[0].url.params["sort"] == "created"


def test_sort_is_not_added_to_the_search_text(monkeypatch):
    seen = capture_request(monkeypatch)
    run(github_client.search_issues("octo", "demo", "timeout", sort="newest"))

    assert "sort" not in seen[0].url.params["q"]


@pytest.mark.parametrize("bad_sort", ["", "oldest", "stars", "created", "best match"])
def test_unknown_sort_is_rejected(monkeypatch, bad_sort):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="sort must be"):
        run(github_client.search_issues("octo", "demo", "timeout", sort=bad_sort))
