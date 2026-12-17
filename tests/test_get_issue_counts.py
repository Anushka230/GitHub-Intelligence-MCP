# offline tests for get_issue_counts, fake GitHub responses

import httpx
import pytest

import github_client
from fake_github import run, use_fake_github


def fake_repo(open_issues_count=195, has_issues=True):
    # open_issues_count on a real repo counts issues AND pull requests together
    return {"open_issues_count": open_issues_count, "has_issues": has_issues}


def serve(monkeypatch, open_count=132, closed_count=1380, repo=None, incomplete=False):
    # answers the repo lookup and the two searches, remembers every request
    seen = []
    repo_body = repo if repo is not None else fake_repo()

    def handler(request):
        seen.append(request)
        if request.url.path.startswith("/repos/"):
            return httpx.Response(200, json=repo_body)
        query = request.url.params["q"]
        total = open_count if "state:open" in query else closed_count
        return httpx.Response(
            200, json={"total_count": total, "incomplete_results": incomplete, "items": []}
        )

    use_fake_github(monkeypatch, handler)
    return seen


def searches(seen):
    return [r for r in seen if r.url.path == "/search/issues"]


def forbid_network(monkeypatch):
    def handler(request):
        raise AssertionError("should not call GitHub for invalid input")

    use_fake_github(monkeypatch, handler)


def test_returns_open_closed_and_total(monkeypatch):
    serve(monkeypatch, open_count=132, closed_count=1380)

    result = run(github_client.get_issue_counts("octo", "demo"))

    assert result == {
        "repository": "octo/demo",
        "issues_enabled": True,
        "open": 132,
        "closed": 1380,
        "total": 1512,
    }


def test_zero_issues_is_a_normal_answer(monkeypatch):
    serve(monkeypatch, open_count=0, closed_count=0)

    result = run(github_client.get_issue_counts("octo", "demo"))

    assert (result["open"], result["closed"], result["total"]) == (0, 0, 0)


def test_pull_requests_are_not_counted_as_issues(monkeypatch):
    # the repo says 195 open items, but 63 of them are pull requests
    seen = serve(monkeypatch, open_count=132, repo=fake_repo(open_issues_count=195))

    result = run(github_client.get_issue_counts("octo", "demo"))

    assert result["open"] == 132
    for request in searches(seen):
        query = request.url.params["q"]
        assert "is:issue" in query
        assert "is:pr" not in query


def test_each_search_is_limited_to_the_repo_and_one_state(monkeypatch):
    seen = serve(monkeypatch)

    run(github_client.get_issue_counts("octo", "demo"))

    queries = [r.url.params["q"] for r in searches(seen)]
    assert queries == [
        "repo:octo/demo is:issue state:open",
        "repo:octo/demo is:issue state:closed",
    ]


def test_searches_ask_for_a_single_result_because_only_the_total_matters(monkeypatch):
    seen = serve(monkeypatch)

    run(github_client.get_issue_counts("octo", "demo"))

    assert [r.url.params["per_page"] for r in searches(seen)] == ["1", "1"]


def test_the_repository_is_looked_up_first(monkeypatch):
    seen = serve(monkeypatch)

    run(github_client.get_issue_counts("octo", "demo"))

    assert seen[0].url.path == "/repos/octo/demo"
    assert len(seen) == 3
    assert all(r.method == "GET" for r in seen)


def test_repo_with_issues_turned_off_returns_zeros_without_searching(monkeypatch):
    seen = serve(monkeypatch, repo=fake_repo(has_issues=False))

    result = run(github_client.get_issue_counts("octo", "demo"))

    assert result == {
        "repository": "octo/demo",
        "issues_enabled": False,
        "open": 0,
        "closed": 0,
        "total": 0,
    }
    assert searches(seen) == []


def test_missing_repository_is_reported_and_nothing_is_searched(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(404)

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError) as problem:
        run(github_client.get_issue_counts("octo", "nope"))

    assert str(problem.value) == "Repository 'octo/nope' was not found."
    assert len(seen) == 1


@pytest.mark.parametrize(
    "owner, repo",
    [("", "demo"), ("octo", ""), ("a b", "demo"), ("octo", "de/mo"), ("../x", "demo"), ("octo", "a?b=1"), (None, "demo"), ("octo", None), (5, "demo")],
)
def test_owner_and_repo_must_look_like_names(monkeypatch, owner, repo):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="plain names"):
        run(github_client.get_issue_counts(owner, repo))


def test_search_that_did_not_finish_is_an_error_not_a_wrong_number(monkeypatch):
    serve(monkeypatch, incomplete=True)

    with pytest.raises(github_client.GitHubError, match="did not finish"):
        run(github_client.get_issue_counts("octo", "demo"))


def test_rate_limit_on_the_search_is_reported(monkeypatch):
    def handler(request):
        if request.url.path.startswith("/repos/"):
            return httpx.Response(200, json=fake_repo())
        return httpx.Response(403, headers={"x-ratelimit-remaining": "0"})

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError, match="rate limit"):
        run(github_client.get_issue_counts("octo", "demo"))


def test_rejected_token_gets_a_clear_message_without_leaking_it(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "fake-token-value")
    use_fake_github(monkeypatch, lambda request: httpx.Response(401))

    with pytest.raises(github_client.GitHubError) as problem:
        run(github_client.get_issue_counts("octo", "demo"))

    assert "token" in str(problem.value)
    assert "fake-token-value" not in str(problem.value)


def test_error_on_the_second_search_is_reported(monkeypatch):
    def handler(request):
        if request.url.path.startswith("/repos/"):
            return httpx.Response(200, json=fake_repo())
        if "state:open" in request.url.params["q"]:
            return httpx.Response(200, json={"total_count": 3, "incomplete_results": False, "items": []})
        return httpx.Response(500)

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError, match="500"):
        run(github_client.get_issue_counts("octo", "demo"))


def test_network_failure_is_reported(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("no internet")

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError, match="Could not reach GitHub"):
        run(github_client.get_issue_counts("octo", "demo"))
