# offline tests for get_repository_languages, fake GitHub responses

import httpx
import pytest

import github_client
from fake_github import reply_with, run, use_fake_github


def test_languages_are_sorted_with_bytes_and_percent(monkeypatch):
    use_fake_github(monkeypatch, reply_with({"Shell": 100, "Python": 800, "HTML": 100}))

    result = run(github_client.get_repository_languages("octo", "demo"))

    assert result == {
        "repository": "octo/demo",
        "total_bytes": 1000,
        "languages": [
            {"language": "Python", "bytes": 800, "percent": 80.0},
            {"language": "HTML", "bytes": 100, "percent": 10.0},
            {"language": "Shell", "bytes": 100, "percent": 10.0},
        ],
    }


def test_percent_is_rounded_to_one_decimal(monkeypatch):
    use_fake_github(monkeypatch, reply_with({"A": 1, "B": 2}))

    result = run(github_client.get_repository_languages("octo", "demo"))

    assert [row["percent"] for row in result["languages"]] == [66.7, 33.3]


def test_a_repo_without_code_gives_an_empty_list(monkeypatch):
    use_fake_github(monkeypatch, reply_with({}))

    result = run(github_client.get_repository_languages("octo", "docs-only"))

    assert result == {"repository": "octo/docs-only", "total_bytes": 0, "languages": []}


def test_asks_the_languages_endpoint(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={})

    use_fake_github(monkeypatch, handler)

    run(github_client.get_repository_languages("octo", "demo"))

    assert seen[0].url.path == "/repos/octo/demo/languages"


def test_missing_repo_says_so(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(404, json={}))

    with pytest.raises(github_client.GitHubNotFound, match="octo/gone"):
        run(github_client.get_repository_languages("octo", "gone"))


def test_bad_names_are_refused_before_any_request(monkeypatch):
    def handler(request):
        raise AssertionError("no request expected")

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError):
        run(github_client.get_repository_languages("octo", ".."))
