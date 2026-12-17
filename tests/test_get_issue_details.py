# offline tests for get_issue_details, fake GitHub responses

import httpx
import pytest

import github_client
from fake_github import run, use_fake_github


def make_issue(number=7, **extra):
    issue = {
        "number": number,
        "title": f"Issue {number}",
        "state": "open",
        "state_reason": None,
        "html_url": f"https://github.com/octo/demo/issues/{number}",
        "user": {"login": "alice"},
        "labels": [{"name": "bug"}, {"name": "help wanted"}],
        "assignees": [{"login": "bob"}, {"login": "carol"}],
        "milestone": {"title": "v1.0"},
        "comments": 4,
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-02T00:00:00Z",
        "closed_at": None,
        "body": "Steps to reproduce...",
    }
    issue.update(extra)
    return issue


def serve(monkeypatch, issue=None, issue_status=200, repo_status=200):
    # one fake GitHub: the issue url and the repo url can answer differently
    seen = []

    def handler(request):
        seen.append(request)
        if "/issues/" in request.url.path:
            if issue_status == 200:
                return httpx.Response(200, json=issue if issue is not None else make_issue())
            return httpx.Response(issue_status, json={"message": "x"})
        return httpx.Response(repo_status, json={"full_name": "octo/demo"})

    use_fake_github(monkeypatch, handler)
    return seen


def forbid_network(monkeypatch):
    def handler(request):
        raise AssertionError("should not call GitHub for invalid input")

    use_fake_github(monkeypatch, handler)


def test_returns_clean_issue_fields(monkeypatch):
    serve(monkeypatch)

    result = run(github_client.get_issue_details("octo", "demo", 7))

    assert result == {
        "number": 7,
        "title": "Issue 7",
        "state": "open",
        "state_reason": None,
        "url": "https://github.com/octo/demo/issues/7",
        "author": "alice",
        "labels": ["bug", "help wanted"],
        "assignees": ["bob", "carol"],
        "milestone": "v1.0",
        "comments": 4,
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-02T00:00:00Z",
        "closed_at": None,
        "body": "Steps to reproduce...",
        "body_truncated": False,
    }


def test_closed_issue_has_reason_and_close_date(monkeypatch):
    serve(monkeypatch, make_issue(state="closed", state_reason="completed", closed_at="2026-02-01T00:00:00Z"))

    result = run(github_client.get_issue_details("octo", "demo", 7))

    assert result["state"] == "closed"
    assert result["state_reason"] == "completed"
    assert result["closed_at"] == "2026-02-01T00:00:00Z"


def test_issue_without_labels_assignees_or_milestone(monkeypatch):
    serve(monkeypatch, make_issue(labels=[], assignees=[], milestone=None))

    result = run(github_client.get_issue_details("octo", "demo", 7))

    assert result["labels"] == []
    assert result["assignees"] == []
    assert result["milestone"] is None


def test_deleted_author_becomes_none(monkeypatch):
    serve(monkeypatch, make_issue(user=None))

    assert run(github_client.get_issue_details("octo", "demo", 7))["author"] is None


def test_issue_without_a_body_gives_none(monkeypatch):
    serve(monkeypatch, make_issue(body=None))

    result = run(github_client.get_issue_details("octo", "demo", 7))

    assert result["body"] is None
    assert result["body_truncated"] is False


def test_long_body_is_cut_and_says_so(monkeypatch):
    limit = github_client.MAX_BODY_CHARS
    serve(monkeypatch, make_issue(body="x" * (limit + 500)))

    result = run(github_client.get_issue_details("octo", "demo", 7))

    assert result["body"] == "x" * limit
    assert result["body_truncated"] is True


def test_body_of_exactly_the_limit_is_not_cut(monkeypatch):
    limit = github_client.MAX_BODY_CHARS
    serve(monkeypatch, make_issue(body="y" * limit))

    result = run(github_client.get_issue_details("octo", "demo", 7))

    assert result["body"] == "y" * limit
    assert result["body_truncated"] is False


def test_sends_one_request_to_the_right_url(monkeypatch):
    seen = serve(monkeypatch)

    run(github_client.get_issue_details("octo", "demo", 7))

    assert len(seen) == 1
    assert seen[0].method == "GET"
    assert seen[0].url.path == "/repos/octo/demo/issues/7"


def test_a_pull_request_number_is_refused_clearly(monkeypatch):
    # GitHub answers /issues/{number} for pull requests too, they carry a pull_request key
    serve(monkeypatch, make_issue(pull_request={"url": "https://api.github.com/x"}))

    with pytest.raises(github_client.GitHubError) as problem:
        run(github_client.get_issue_details("octo", "demo", 7))

    assert str(problem.value) == "#7 in octo/demo is a pull request, not an issue."


def test_missing_issue_in_an_existing_repo_says_the_issue_was_not_found(monkeypatch):
    seen = serve(monkeypatch, issue_status=404, repo_status=200)

    with pytest.raises(github_client.GitHubError) as problem:
        run(github_client.get_issue_details("octo", "demo", 999))

    assert str(problem.value) == "Issue #999 was not found in octo/demo."
    assert [r.url.path for r in seen] == ["/repos/octo/demo/issues/999", "/repos/octo/demo"]


def test_missing_repository_says_the_repository_was_not_found(monkeypatch):
    serve(monkeypatch, issue_status=404, repo_status=404)

    with pytest.raises(github_client.GitHubError) as problem:
        run(github_client.get_issue_details("octo", "demo", 7))

    assert str(problem.value) == "Repository 'octo/demo' was not found."


def test_deleted_issue_is_reported_without_a_second_request(monkeypatch):
    seen = serve(monkeypatch, issue_status=410)

    with pytest.raises(github_client.GitHubError) as problem:
        run(github_client.get_issue_details("octo", "demo", 1))

    assert str(problem.value) == "Issue #1 in octo/demo was deleted or moved."
    assert len(seen) == 1


@pytest.mark.parametrize("bad_number", [0, -1, True, False, "7", 1.5, None])
def test_number_must_be_a_whole_number_of_one_or_more(monkeypatch, bad_number):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="number must be"):
        run(github_client.get_issue_details("octo", "demo", bad_number))


@pytest.mark.parametrize(
    "owner, repo",
    [("", "demo"), ("octo", ""), ("a b", "demo"), ("octo", "de/mo"), ("../x", "demo"), (None, "demo"), ("octo", None), (5, "demo")],
)
def test_owner_and_repo_must_look_like_names(monkeypatch, owner, repo):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="plain names"):
        run(github_client.get_issue_details(owner, repo, 7))


def test_rate_limit_is_reported(monkeypatch):
    use_fake_github(
        monkeypatch,
        lambda request: httpx.Response(403, headers={"x-ratelimit-remaining": "0"}),
    )

    with pytest.raises(github_client.GitHubError, match="rate limit"):
        run(github_client.get_issue_details("octo", "demo", 7))


def test_rejected_token_gets_a_clear_message_without_leaking_it(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "fake-token-value")
    use_fake_github(monkeypatch, lambda request: httpx.Response(401))

    with pytest.raises(github_client.GitHubError) as problem:
        run(github_client.get_issue_details("octo", "demo", 7))

    assert "token" in str(problem.value)
    assert "fake-token-value" not in str(problem.value)


def test_unexpected_status_is_reported(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(500))

    with pytest.raises(github_client.GitHubError, match="500"):
        run(github_client.get_issue_details("octo", "demo", 7))


def test_network_failure_is_reported(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("no internet")

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError, match="Could not reach GitHub"):
        run(github_client.get_issue_details("octo", "demo", 7))
