# offline tests for get_pull_request_details and get_pull_request_files

import httpx
import pytest

import github_client
from fake_github import run, use_fake_github


def make_pr(number=7, **extra):
    pr = {
        "number": number,
        "title": f"PR {number}",
        "state": "open",
        "draft": False,
        "html_url": f"https://github.com/octo/demo/pull/{number}",
        "user": {"login": "alice"},
        "head": {"ref": "feature", "repo": {"full_name": "alice/demo"}},
        "base": {"ref": "main"},
        "labels": [{"name": "bug"}],
        "assignees": [{"login": "bob"}],
        "requested_reviewers": [{"login": "carol"}],
        "milestone": {"title": "v1"},
        "mergeable": True,
        "mergeable_state": "clean",
        "merged": False,
        "merged_at": None,
        "merged_by": None,
        "commits": 3,
        "additions": 40,
        "deletions": 5,
        "changed_files": 2,
        "comments": 1,
        "review_comments": 4,
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-02T00:00:00Z",
        "closed_at": None,
        "body": "Fixes the thing.",
    }
    pr.update(extra)
    return pr


def make_file(name, **extra):
    item = {"filename": name, "status": "modified", "additions": 3, "deletions": 1, "changes": 4,
            "patch": "@@ -1 +1 @@\n-a\n+b"}
    item.update(extra)
    return item


def answer_by_path(monkeypatch, routes):
    # routes: path -> (status, json). Returns the list of requests seen.
    seen = []

    def handler(request):
        seen.append(request)
        status, body = routes.get(request.url.path, (404, {}))
        return httpx.Response(status, json=body)

    use_fake_github(monkeypatch, handler)
    return seen


def forbid_network(monkeypatch):
    def handler(request):
        raise AssertionError("should not call GitHub for invalid input")

    use_fake_github(monkeypatch, handler)


# ---- get_pull_request_details ----

def test_details_returns_clean_fields(monkeypatch):
    answer_by_path(monkeypatch, {"/repos/octo/demo/pulls/7": (200, make_pr(7))})

    result = run(github_client.get_pull_request_details("octo", "demo", 7))

    assert result == {
        "number": 7,
        "title": "PR 7",
        "state": "open",
        "draft": False,
        "url": "https://github.com/octo/demo/pull/7",
        "author": "alice",
        "head": "feature",
        "head_repo": "alice/demo",
        "base": "main",
        "labels": ["bug"],
        "assignees": ["bob"],
        "requested_reviewers": ["carol"],
        "milestone": "v1",
        "mergeable": True,
        "mergeable_state": "clean",
        "merged_by": None,
        "commits": 3,
        "additions": 40,
        "deletions": 5,
        "changed_files": 2,
        "comments": 1,
        "review_comments": 4,
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-02T00:00:00Z",
        "closed_at": None,
        "merged_at": None,
        "body": "Fixes the thing.",
        "body_truncated": False,
    }


def test_details_merged_and_closed_states(monkeypatch):
    merged = make_pr(1, state="closed", merged=True, merged_at="2026-02-01T00:00:00Z",
                     merged_by={"login": "dave"}, closed_at="2026-02-01T00:00:00Z")
    closed = make_pr(2, state="closed", closed_at="2026-02-01T00:00:00Z")
    answer_by_path(monkeypatch, {
        "/repos/octo/demo/pulls/1": (200, merged),
        "/repos/octo/demo/pulls/2": (200, closed),
    })

    one = run(github_client.get_pull_request_details("octo", "demo", 1))
    two = run(github_client.get_pull_request_details("octo", "demo", 2))

    assert one["state"] == "merged" and one["merged_by"] == "dave"
    assert two["state"] == "closed" and two["merged_by"] is None


def test_details_copes_with_missing_optional_data(monkeypatch):
    # a deleted fork has no head repo, an unfinished check has mergeable null, a ghost user is null
    pr = make_pr(3, user=None, milestone=None, body=None, mergeable=None, labels=[], assignees=[],
                 requested_reviewers=[])
    pr["head"] = {"ref": "gone", "repo": None}
    answer_by_path(monkeypatch, {"/repos/octo/demo/pulls/3": (200, pr)})

    result = run(github_client.get_pull_request_details("octo", "demo", 3))

    assert result["author"] is None
    assert result["head_repo"] is None
    assert result["milestone"] is None
    assert result["mergeable"] is None
    assert result["body"] is None and result["body_truncated"] is False


def test_details_long_text_is_cut(monkeypatch):
    long_text = "x" * (github_client.MAX_BODY_CHARS + 50)
    answer_by_path(monkeypatch, {"/repos/octo/demo/pulls/4": (200, make_pr(4, body=long_text))})

    result = run(github_client.get_pull_request_details("octo", "demo", 4))

    assert len(result["body"]) == github_client.MAX_BODY_CHARS
    assert result["body_truncated"] is True


def test_details_missing_pull_request_in_an_existing_repo(monkeypatch):
    seen = answer_by_path(monkeypatch, {"/repos/octo/demo": (200, {})})

    with pytest.raises(github_client.GitHubError, match=r"Pull request #99 was not found in octo/demo") as info:
        run(github_client.get_pull_request_details("octo", "demo", 99))

    assert "get_issue_details" in str(info.value)
    assert [r.url.path for r in seen] == ["/repos/octo/demo/pulls/99", "/repos/octo/demo"]


def test_details_missing_repo_says_the_repo_is_missing(monkeypatch):
    answer_by_path(monkeypatch, {})

    with pytest.raises(github_client.GitHubNotFound, match="Repository 'octo/gone' was not found"):
        run(github_client.get_pull_request_details("octo", "gone", 1))


@pytest.mark.parametrize("bad", [0, -1, True, False, "7", 2.5, None])
def test_details_bad_number_is_refused_before_any_request(monkeypatch, bad):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="number must be a whole number of 1 or more"):
        run(github_client.get_pull_request_details("octo", "demo", bad))


# ---- get_pull_request_files ----

def test_files_returns_clean_fields_without_the_diff(monkeypatch):
    items = [make_file("a.py"), make_file("new_name.py", status="renamed", previous_filename="old_name.py")]
    answer_by_path(monkeypatch, {"/repos/octo/demo/pulls/7/files": (200, items)})

    result = run(github_client.get_pull_request_files("octo", "demo", 7))

    assert result == [
        {"filename": "a.py", "status": "modified", "additions": 3, "deletions": 1, "changes": 4,
         "previous_filename": None},
        {"filename": "new_name.py", "status": "renamed", "additions": 3, "deletions": 1, "changes": 4,
         "previous_filename": "old_name.py"},
    ]


def test_files_asks_for_limit_items_in_one_request(monkeypatch):
    seen = answer_by_path(monkeypatch, {"/repos/octo/demo/pulls/7/files": (200, [])})

    run(github_client.get_pull_request_files("octo", "demo", 7, limit=25))

    assert len(seen) == 1
    assert seen[0].url.params["per_page"] == "25"


def test_files_default_limit_is_30_and_cuts_extra_items(monkeypatch):
    items = [make_file(f"f{n}.py") for n in range(50)]
    seen = answer_by_path(monkeypatch, {"/repos/octo/demo/pulls/7/files": (200, items)})

    result = run(github_client.get_pull_request_files("octo", "demo", 7))

    assert seen[0].url.params["per_page"] == "30"
    assert len(result) == 30


def test_files_empty_pull_request_gives_an_empty_list(monkeypatch):
    answer_by_path(monkeypatch, {"/repos/octo/demo/pulls/7/files": (200, [])})

    assert run(github_client.get_pull_request_files("octo", "demo", 7)) == []


def test_files_missing_pull_request_in_an_existing_repo(monkeypatch):
    answer_by_path(monkeypatch, {"/repos/octo/demo": (200, {})})

    with pytest.raises(github_client.GitHubError, match=r"Pull request #5 was not found in octo/demo"):
        run(github_client.get_pull_request_files("octo", "demo", 5))


def test_files_missing_repo_says_the_repo_is_missing(monkeypatch):
    answer_by_path(monkeypatch, {})

    with pytest.raises(github_client.GitHubNotFound, match="Repository 'octo/gone' was not found"):
        run(github_client.get_pull_request_files("octo", "gone", 5))


@pytest.mark.parametrize("bad", [0, -3, True, "1", None, 1.5])
def test_files_bad_number_is_refused_before_any_request(monkeypatch, bad):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="number must be a whole number of 1 or more"):
        run(github_client.get_pull_request_files("octo", "demo", bad))


@pytest.mark.parametrize("bad", [0, 101, True, "5", None])
def test_files_bad_limit_is_refused_before_any_request(monkeypatch, bad):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="limit must be between 1 and 100"):
        run(github_client.get_pull_request_files("octo", "demo", 7, limit=bad))
