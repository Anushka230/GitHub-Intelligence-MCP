# offline tests for get_issues_by_label, get_issues_by_assignee and get_old_issues

from datetime import datetime, timezone

import httpx
import pytest

import github_client
from fake_github import reply_with, run, serve_pages, use_fake_github

NOW = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setattr(github_client, "_now", lambda: NOW)


def make_issue(number, created="2026-01-01T00:00:00Z", **extra):
    issue = {
        "number": number,
        "title": f"Issue {number}",
        "state": "open",
        "html_url": f"https://github.com/octo/demo/issues/{number}",
        "user": {"login": "alice"},
        "assignees": [{"login": "bob"}],
        "labels": [{"name": "bug"}],
        "comments": 1,
        "created_at": created,
        "updated_at": "2026-02-01T00:00:00Z",
        "closed_at": None,
    }
    issue.update(extra)
    return issue


def make_pr(number, **extra):
    return make_issue(number, pull_request={"url": "https://example.test"}, **extra)


def capture(monkeypatch, items=None):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=items if items is not None else [])

    use_fake_github(monkeypatch, handler)
    return seen


def forbid_network(monkeypatch):
    def handler(request):
        raise AssertionError("should not call GitHub for invalid input")

    use_fake_github(monkeypatch, handler)


def numbers(result):
    return [issue["number"] for issue in result]


# ---- get_issues_by_label ----

def test_label_sends_the_label_and_state(monkeypatch):
    seen = capture(monkeypatch)

    run(github_client.get_issues_by_label("octo", "demo", " help wanted ", state="closed"))

    params = seen[0].url.params
    assert seen[0].url.path == "/repos/octo/demo/issues"
    assert params["labels"] == "help wanted"
    assert params["state"] == "closed"


def test_label_result_has_issue_fields_and_assignees_and_no_prs(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_pr(1), make_issue(2)]))

    result = run(github_client.get_issues_by_label("octo", "demo", "bug"))

    assert numbers(result) == [2]
    assert result[0]["assignees"] == ["bob"]
    assert result[0]["labels"] == ["bug"]
    assert result[0]["author"] == "alice"


def test_label_limit_caps_the_result(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_issue(n) for n in range(1, 8)]))

    assert numbers(run(github_client.get_issues_by_label("octo", "demo", "bug", limit=3))) == [1, 2, 3]


def test_label_follows_pages_when_prs_fill_the_first_one(monkeypatch):
    page1 = [make_pr(n) for n in range(1, 101)]
    page2 = [make_issue(n) for n in range(101, 104)]
    asked = serve_pages(monkeypatch, [page1, page2])

    result = run(github_client.get_issues_by_label("octo", "demo", "bug", limit=3))

    assert numbers(result) == [101, 102, 103]
    assert asked == [1, 2]


@pytest.mark.parametrize("bad", ["", "   ", None, 5, "a,b", "x" * 101, "bug\nfix", "bug\x00"])
def test_bad_label_is_refused_before_any_request(monkeypatch, bad):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="label"):
        run(github_client.get_issues_by_label("octo", "demo", bad))


def test_label_state_is_checked(monkeypatch):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="state must be"):
        run(github_client.get_issues_by_label("octo", "demo", "bug", state="merged"))


# ---- get_issues_by_assignee ----

def test_assignee_sends_the_login(monkeypatch):
    seen = capture(monkeypatch)

    run(github_client.get_issues_by_assignee("octo", "demo", "bob"))

    assert seen[0].url.params["assignee"] == "bob"
    assert seen[0].url.params["state"] == "open"


def test_assignee_none_means_unassigned_issues(monkeypatch):
    seen = capture(monkeypatch)

    run(github_client.get_issues_by_assignee("octo", "demo", "none"))

    assert seen[0].url.params["assignee"] == "none"


def test_assignee_result_shows_who_is_assigned(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_issue(4, assignees=[{"login": "bob"}, {"login": "eve"}]), make_pr(5)]))

    result = run(github_client.get_issues_by_assignee("octo", "demo", "bob"))

    assert numbers(result) == [4]
    assert result[0]["assignees"] == ["bob", "eve"]


@pytest.mark.parametrize("bad", ["", " ", None, 7, "*", "a b", "bob,eve", "bob\n", "..", "x" * 101])
def test_bad_assignee_is_refused_before_any_request(monkeypatch, bad):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="assignee"):
        run(github_client.get_issues_by_assignee("octo", "demo", bad))


def test_assignee_limit_is_checked(monkeypatch):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="limit must be between 1 and 30"):
        run(github_client.get_issues_by_assignee("octo", "demo", "bob", limit=31))


# ---- get_old_issues ----

def test_old_issues_asks_for_open_issues_oldest_first(monkeypatch):
    seen = capture(monkeypatch)

    run(github_client.get_old_issues("octo", "demo"))

    params = seen[0].url.params
    assert params["state"] == "open"
    assert params["sort"] == "created"
    assert params["direction"] == "asc"


def test_old_issues_keeps_only_issues_older_than_the_given_days(monkeypatch):
    items = [
        make_issue(1, created="2026-01-01T00:00:00Z"),  # 351 days
        make_issue(2, created="2026-09-01T00:00:00Z"),  # 108 days
        make_issue(3, created="2026-12-01T00:00:00Z"),  # 17 days, too new
        make_issue(4, created="2026-12-10T00:00:00Z"),  # 8 days, too new
    ]
    use_fake_github(monkeypatch, reply_with(items))

    result = run(github_client.get_old_issues("octo", "demo", days=90))

    assert numbers(result) == [1, 2]
    assert [issue["age_days"] for issue in result] == [351, 108]


def test_old_issues_default_is_90_days(monkeypatch):
    items = [make_issue(1, created="2026-08-01T00:00:00Z"), make_issue(2, created="2026-09-20T00:00:00Z")]
    use_fake_github(monkeypatch, reply_with(items))

    # 89 days old is not old enough, 139 days is
    assert numbers(run(github_client.get_old_issues("octo", "demo"))) == [1]


def test_old_issues_leaves_out_pull_requests(monkeypatch):
    items = [make_pr(1, created="2025-01-01T00:00:00Z"), make_issue(2, created="2025-02-01T00:00:00Z")]
    use_fake_github(monkeypatch, reply_with(items))

    assert numbers(run(github_client.get_old_issues("octo", "demo", days=30))) == [2]


def test_old_issues_limit_caps_the_result(monkeypatch):
    items = [make_issue(n, created="2025-01-01T00:00:00Z") for n in range(1, 10)]
    use_fake_github(monkeypatch, reply_with(items))

    assert numbers(run(github_client.get_old_issues("octo", "demo", days=30, limit=4))) == [1, 2, 3, 4]


def test_old_issues_stops_asking_for_pages_once_issues_are_too_new(monkeypatch):
    # only 20 old issues exist, the limit is 30, so without the early stop page 2 would be asked
    page1 = [make_issue(n, created="2025-01-01T00:00:00Z") for n in range(1, 21)] + [
        make_issue(n, created="2026-12-17T00:00:00Z") for n in range(21, 101)
    ]
    asked = serve_pages(monkeypatch, [page1, [make_issue(999)]])

    result = run(github_client.get_old_issues("octo", "demo", days=30, limit=30))

    assert numbers(result) == list(range(1, 21))
    assert asked == [1]


def test_an_issue_exactly_as_old_as_days_counts_as_old(monkeypatch):
    # NOW is 2026-12-18 12:00, so this one is exactly 90 days old
    use_fake_github(monkeypatch, reply_with([make_issue(1, created="2026-09-19T12:00:00Z")]))

    result = run(github_client.get_old_issues("octo", "demo", days=90))

    assert numbers(result) == [1]
    assert result[0]["age_days"] == 90


def test_old_issues_follows_pages_to_find_enough(monkeypatch):
    # page 1 is mostly pull requests, so it holds only 10 issues and page 2 is needed
    page1 = [make_issue(n, created="2025-01-01T00:00:00Z") if n % 10 == 0 else make_pr(n) for n in range(1, 101)]
    page2 = [make_issue(n, created="2025-02-01T00:00:00Z") for n in range(101, 121)]
    asked = serve_pages(monkeypatch, [page1, page2])

    result = run(github_client.get_old_issues("octo", "demo", days=30, limit=15))

    assert len(result) == 15
    assert asked == [1, 2]


def test_old_issues_none_found_gives_an_empty_list(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_issue(1, created="2026-12-17T00:00:00Z")]))

    assert run(github_client.get_old_issues("octo", "demo", days=30)) == []


@pytest.mark.parametrize("bad", [0, -1, 3651, True, "30", 2.5, None])
def test_bad_days_is_refused_before_any_request(monkeypatch, bad):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="days must be between 1 and 3650"):
        run(github_client.get_old_issues("octo", "demo", days=bad))


@pytest.mark.parametrize("bad", [0, 31, True, None])
def test_old_issues_bad_limit_is_refused(monkeypatch, bad):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="limit must be between 1 and 30"):
        run(github_client.get_old_issues("octo", "demo", limit=bad))
