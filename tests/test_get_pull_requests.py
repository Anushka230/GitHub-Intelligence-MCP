# offline tests for get_pull_requests, fake GitHub responses

import httpx
import pytest

import github_client
from fake_github import reply_with, run, use_fake_github


def make_pr(number=5, **extra):
    pr = {
        "number": number,
        "title": f"PR {number}",
        "state": "open",
        "draft": False,
        "user": {"login": "alice"},
        "html_url": f"https://github.com/octo/demo/pull/{number}",
        "head": {"ref": "feature-x"},
        "base": {"ref": "main"},
        "labels": [{"name": "bug"}, {"name": "needs review"}],
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-02T00:00:00Z",
        "closed_at": None,
        "merged_at": None,
    }
    pr.update(extra)
    return pr


def capture_request(monkeypatch, items=None):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=items or [])

    use_fake_github(monkeypatch, handler)
    return seen


def forbid_network(monkeypatch):
    def handler(request):
        raise AssertionError("should not call GitHub for invalid input")

    use_fake_github(monkeypatch, handler)


def test_returns_clean_pull_request_fields(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_pr(5)]))

    result = run(github_client.get_pull_requests("octo", "demo"))

    assert result == [
        {
            "number": 5,
            "title": "PR 5",
            "state": "open",
            "draft": False,
            "author": "alice",
            "head": "feature-x",
            "base": "main",
            "labels": ["bug", "needs review"],
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-02T00:00:00Z",
            "closed_at": None,
            "merged_at": None,
            "url": "https://github.com/octo/demo/pull/5",
        }
    ]


def test_closed_and_merged_pull_request_is_called_merged(monkeypatch):
    pr = make_pr(state="closed", closed_at="2026-02-01T00:00:00Z", merged_at="2026-02-01T00:00:00Z")
    use_fake_github(monkeypatch, reply_with([pr]))

    result = run(github_client.get_pull_requests("octo", "demo", state="closed"))

    assert result[0]["state"] == "merged"
    assert result[0]["merged_at"] == "2026-02-01T00:00:00Z"


def test_closed_without_merge_stays_closed(monkeypatch):
    pr = make_pr(state="closed", closed_at="2026-02-01T00:00:00Z", merged_at=None)
    use_fake_github(monkeypatch, reply_with([pr]))

    result = run(github_client.get_pull_requests("octo", "demo", state="closed"))

    assert result[0]["state"] == "closed"
    assert result[0]["merged_at"] is None


def test_draft_flag_is_kept(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_pr(draft=True)]))

    assert run(github_client.get_pull_requests("octo", "demo"))[0]["draft"] is True


def test_deleted_author_becomes_none(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_pr(user=None)]))

    assert run(github_client.get_pull_requests("octo", "demo"))[0]["author"] is None


def test_no_pull_requests_gives_empty_list(monkeypatch):
    use_fake_github(monkeypatch, reply_with([]))

    assert run(github_client.get_pull_requests("octo", "demo")) == []


def test_keeps_the_order_github_sends(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_pr(9), make_pr(7), make_pr(8)]))

    result = run(github_client.get_pull_requests("octo", "demo"))

    assert [pr["number"] for pr in result] == [9, 7, 8]


def test_sends_the_right_request(monkeypatch):
    seen = capture_request(monkeypatch)

    run(github_client.get_pull_requests("octo", "demo"))

    assert len(seen) == 1
    request = seen[0]
    assert request.method == "GET"
    assert request.url.path == "/repos/octo/demo/pulls"
    assert dict(request.url.params) == {
        "state": "open",
        "sort": "created",
        "direction": "desc",
        "per_page": "10",
        "page": "1",
    }


@pytest.mark.parametrize("state", ["open", "closed", "all"])
def test_state_is_sent_to_github(monkeypatch, state):
    seen = capture_request(monkeypatch)

    run(github_client.get_pull_requests("octo", "demo", state=state))

    assert seen[0].url.params["state"] == state


def test_state_ignores_capitals_and_spaces(monkeypatch):
    seen = capture_request(monkeypatch)

    run(github_client.get_pull_requests("octo", "demo", state="  Closed "))

    assert seen[0].url.params["state"] == "closed"


@pytest.mark.parametrize("bad_state", ["bogus", "", "merged", None, 5])
def test_unknown_state_is_rejected_without_calling_github(monkeypatch, bad_state):
    # GitHub answers 200 and ignores a state it does not know, so the tool has to check it
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="state must be open, closed or all"):
        run(github_client.get_pull_requests("octo", "demo", state=bad_state))


def test_limit_is_sent_as_per_page_in_a_single_request(monkeypatch):
    seen = capture_request(monkeypatch)

    run(github_client.get_pull_requests("octo", "demo", limit=100))

    assert len(seen) == 1
    assert seen[0].url.params["per_page"] == "100"


def test_limit_caps_the_result_even_if_github_sends_more(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_pr(n) for n in range(10)]))

    assert len(run(github_client.get_pull_requests("octo", "demo", limit=3))) == 3


@pytest.mark.parametrize("bad_limit", [0, -1, 101, 1000, True, False, "5", 2.5, None])
def test_limit_out_of_range_is_rejected(monkeypatch, bad_limit):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="limit must be between 1 and 100"):
        run(github_client.get_pull_requests("octo", "demo", limit=bad_limit))


@pytest.mark.parametrize(
    "owner, repo",
    [("", "demo"), ("octo", ""), ("a b", "demo"), ("octo", "de/mo"), ("../x", "demo"), (None, "demo"), ("octo", None), (5, "demo")],
)
def test_owner_and_repo_must_look_like_names(monkeypatch, owner, repo):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="plain names"):
        run(github_client.get_pull_requests(owner, repo))


def test_missing_repository_is_reported(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(404))

    with pytest.raises(github_client.GitHubError) as problem:
        run(github_client.get_pull_requests("octo", "nope"))

    assert str(problem.value) == "Repository 'octo/nope' was not found."


def test_rate_limit_is_reported(monkeypatch):
    use_fake_github(
        monkeypatch,
        lambda request: httpx.Response(403, headers={"x-ratelimit-remaining": "0"}),
    )

    with pytest.raises(github_client.GitHubError, match="rate limit"):
        run(github_client.get_pull_requests("octo", "demo"))


def test_rejected_token_gets_a_clear_message_without_leaking_it(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "fake-token-value")
    use_fake_github(monkeypatch, lambda request: httpx.Response(401))

    with pytest.raises(github_client.GitHubError) as problem:
        run(github_client.get_pull_requests("octo", "demo"))

    assert "token" in str(problem.value)
    assert "fake-token-value" not in str(problem.value)


def test_unexpected_status_is_reported(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(500))

    with pytest.raises(github_client.GitHubError, match="500"):
        run(github_client.get_pull_requests("octo", "demo"))


def test_network_failure_is_reported(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("no internet")

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError, match="Could not reach GitHub"):
        run(github_client.get_pull_requests("octo", "demo"))
