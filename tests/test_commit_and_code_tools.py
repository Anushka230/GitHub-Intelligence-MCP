# offline tests for get_commit_details and search_code

import httpx
import pytest

import github_client
from fake_github import run, use_fake_github

SHA = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"


def make_commit(**extra):
    commit = {
        "sha": SHA,
        "html_url": f"https://github.com/octo/demo/commit/{SHA}",
        "commit": {
            "message": "Fix the thing\n\nLonger explanation.",
            "author": {"name": "Alice A", "date": "2026-01-02T03:04:05Z"},
        },
        "author": {"login": "alice"},
        "parents": [{"sha": "p1"}],
        "stats": {"additions": 10, "deletions": 4, "total": 14},
        "files": [
            {"filename": "a.py", "status": "modified", "additions": 6, "deletions": 4, "changes": 10, "patch": "@@"},
            {"filename": "b.py", "status": "added", "additions": 4, "deletions": 0, "changes": 4},
        ],
    }
    commit.update(extra)
    return commit


def make_hit(path):
    return {"name": path.split("/")[-1], "path": path, "sha": "x", "html_url": f"https://github.com/octo/demo/blob/main/{path}",
            "repository": {"full_name": "octo/demo"}, "score": 1.0}


def answer_by_path(monkeypatch, routes):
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


# ---- get_commit_details ----

def test_commit_details_returns_clean_fields_without_the_diff(monkeypatch):
    answer_by_path(monkeypatch, {f"/repos/octo/demo/commits/{SHA}": (200, make_commit())})

    result = run(github_client.get_commit_details("octo", "demo", SHA))

    assert result == {
        "sha": SHA,
        "message": "Fix the thing\n\nLonger explanation.",
        "message_truncated": False,
        "author_name": "Alice A",
        "author_login": "alice",
        "date": "2026-01-02T03:04:05Z",
        "url": f"https://github.com/octo/demo/commit/{SHA}",
        "parents": 1,
        "additions": 10,
        "deletions": 4,
        "files_total": 2,
        "files_truncated": False,
        "files": [
            {"filename": "a.py", "status": "modified", "additions": 6, "deletions": 4, "changes": 10,
             "previous_filename": None},
            {"filename": "b.py", "status": "added", "additions": 4, "deletions": 0, "changes": 4,
             "previous_filename": None},
        ],
    }


def test_commit_details_default_ref_is_head(monkeypatch):
    seen = answer_by_path(monkeypatch, {"/repos/octo/demo/commits/HEAD": (200, make_commit())})

    run(github_client.get_commit_details("octo", "demo"))
    run(github_client.get_commit_details("octo", "demo", ref=""))

    assert [r.url.path for r in seen] == ["/repos/octo/demo/commits/HEAD"] * 2


def test_commit_details_accepts_branch_names_with_a_slash(monkeypatch):
    seen = answer_by_path(monkeypatch, {"/repos/octo/demo/commits/feature/x-1": (200, make_commit())})

    run(github_client.get_commit_details("octo", "demo", "feature/x-1"))

    assert seen[0].url.path == "/repos/octo/demo/commits/feature/x-1"


def test_commit_details_files_are_cut_at_the_limit_and_say_so(monkeypatch):
    files = [{"filename": f"f{n}.py", "status": "added", "additions": 1, "deletions": 0, "changes": 1} for n in range(40)]
    answer_by_path(monkeypatch, {"/repos/octo/demo/commits/HEAD": (200, make_commit(files=files))})

    result = run(github_client.get_commit_details("octo", "demo", limit=5))

    assert len(result["files"]) == 5
    assert result["files_total"] == 40
    assert result["files_truncated"] is True


def test_commit_details_merge_commit_and_missing_author(monkeypatch):
    commit = make_commit(author=None, parents=[{"sha": "p1"}, {"sha": "p2"}], files=[])
    answer_by_path(monkeypatch, {"/repos/octo/demo/commits/HEAD": (200, commit)})

    result = run(github_client.get_commit_details("octo", "demo"))

    assert result["parents"] == 2
    assert result["author_login"] is None
    assert result["files"] == [] and result["files_total"] == 0


def test_commit_details_long_message_is_cut(monkeypatch):
    commit = make_commit()
    commit["commit"]["message"] = "m" * (github_client.MAX_BODY_CHARS + 10)
    answer_by_path(monkeypatch, {"/repos/octo/demo/commits/HEAD": (200, commit)})

    result = run(github_client.get_commit_details("octo", "demo"))

    assert len(result["message"]) == github_client.MAX_BODY_CHARS
    assert result["message_truncated"] is True


def test_commit_details_renamed_file_keeps_its_old_name(monkeypatch):
    files = [{"filename": "new.py", "status": "renamed", "additions": 0, "deletions": 0, "changes": 0,
              "previous_filename": "old.py"}]
    answer_by_path(monkeypatch, {"/repos/octo/demo/commits/HEAD": (200, make_commit(files=files))})

    result = run(github_client.get_commit_details("octo", "demo"))

    assert result["files"][0]["previous_filename"] == "old.py"


def test_commit_details_missing_commit_in_an_existing_repo(monkeypatch):
    answer_by_path(monkeypatch, {"/repos/octo/demo": (200, {})})

    with pytest.raises(github_client.GitHubError, match="Commit 'abc1234' was not found in octo/demo"):
        run(github_client.get_commit_details("octo", "demo", "abc1234"))


def test_commit_details_unknown_hash_gets_a_422_and_says_not_found(monkeypatch):
    # GitHub answers 422 "No commit found for SHA" for a hash that does not exist
    answer_by_path(monkeypatch, {"/repos/octo/demo/commits/deadbee": (422, {"message": "No commit found for SHA: deadbee"})})

    with pytest.raises(github_client.GitHubError, match="Commit 'deadbee' was not found in octo/demo"):
        run(github_client.get_commit_details("octo", "demo", "deadbee"))


def test_commit_details_missing_repo_says_the_repo_is_missing(monkeypatch):
    answer_by_path(monkeypatch, {})

    with pytest.raises(github_client.GitHubNotFound, match="Repository 'octo/gone' was not found"):
        run(github_client.get_commit_details("octo", "gone"))


@pytest.mark.parametrize("bad", ["a..b", "../x", "main\n", "a b", "x" * 201, 5, ["a"], "a?b", "a#b", "a%2e"])
def test_commit_details_bad_ref_is_refused_before_any_request(monkeypatch, bad):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="ref must be"):
        run(github_client.get_commit_details("octo", "demo", bad))


@pytest.mark.parametrize("bad", [0, 101, True, "5", None])
def test_commit_details_bad_limit_is_refused(monkeypatch, bad):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="limit must be between 1 and 100"):
        run(github_client.get_commit_details("octo", "demo", limit=bad))


# ---- search_code ----

@pytest.fixture
def token(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_FAKE_TOKEN_FOR_TESTS")


def code_answer(items, total=None, incomplete=False):
    return (200, {"total_count": len(items) if total is None else total, "incomplete_results": incomplete, "items": items})


def test_search_code_returns_total_and_clean_hits(monkeypatch, token):
    answer_by_path(monkeypatch, {"/search/code": code_answer([make_hit("src/app.py"), make_hit("README.md")], total=57)})

    result = run(github_client.search_code("octo", "demo", "needle"))

    assert result == {
        "total_count": 57,
        "incomplete_results": False,
        "results": [
            {"path": "src/app.py", "name": "app.py", "url": "https://github.com/octo/demo/blob/main/src/app.py"},
            {"path": "README.md", "name": "README.md", "url": "https://github.com/octo/demo/blob/main/README.md"},
        ],
    }


def test_search_code_is_limited_to_the_one_repository(monkeypatch, token):
    seen = answer_by_path(monkeypatch, {"/search/code": code_answer([])})

    run(github_client.search_code("octo", "demo", "  def main language:python ", limit=5))

    params = seen[0].url.params
    assert params["q"] == "def main language:python repo:octo/demo"
    assert params["per_page"] == "5"


def test_search_code_says_so_when_github_gave_partial_results(monkeypatch, token):
    answer_by_path(monkeypatch, {"/search/code": code_answer([make_hit("a.py")], incomplete=True)})

    assert run(github_client.search_code("octo", "demo", "x"))["incomplete_results"] is True


def test_search_code_no_matches_gives_an_empty_list(monkeypatch, token):
    answer_by_path(monkeypatch, {"/search/code": code_answer([])})

    assert run(github_client.search_code("octo", "demo", "zzz")) == {
        "total_count": 0, "incomplete_results": False, "results": []}


def test_search_code_needs_a_token_and_sends_nothing_without_one(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="needs a GITHUB_TOKEN"):
        run(github_client.search_code("octo", "demo", "x"))


@pytest.mark.parametrize("bad", ["", "  ", None, 3, "x repo:other/thing", "org:evil x", "-user:bob x", "x is:public"])
def test_search_code_bad_query_is_refused_before_any_request(monkeypatch, token, bad):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="search text"):
        run(github_client.search_code("octo", "demo", bad))


def test_search_code_too_long_query_is_refused(monkeypatch, token):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="too long"):
        run(github_client.search_code("octo", "demo", "x" * 250))


@pytest.mark.parametrize("bad", [0, 31, True, "5", None])
def test_search_code_bad_limit_is_refused(monkeypatch, token, bad):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="limit must be between 1 and 30"):
        run(github_client.search_code("octo", "demo", "x", limit=bad))
