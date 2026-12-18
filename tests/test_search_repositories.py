# offline tests for search_repositories, fake GitHub responses

import httpx
import pytest

import github_client
from fake_github import reply_with, run, use_fake_github


def make_item(name, private=False, **extra):
    item = {
        "name": name,
        "full_name": f"octo/{name}",
        "description": f"{name} description",
        "language": "Python",
        "stargazers_count": 7,
        "forks_count": 2,
        "private": private,
        "fork": False,
        "archived": False,
        "updated_at": "2026-01-02T03:04:05Z",
        "html_url": f"https://github.com/octo/{name}",
    }
    item.update(extra)
    return item


def answer(items, total=None):
    return {"total_count": len(items) if total is None else total, "incomplete_results": False, "items": items}


def capture(monkeypatch, payload=None):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=payload if payload is not None else answer([]))

    use_fake_github(monkeypatch, handler)
    return seen


def test_returns_total_and_clean_repo_fields(monkeypatch):
    use_fake_github(monkeypatch, reply_with(answer([make_item("demo")], total=120)))

    result = run(github_client.search_repositories("demo"))

    assert result == {
        "total_count": 120,
        "repositories": [
            {
                "full_name": "octo/demo",
                "description": "demo description",
                "language": "Python",
                "stars": 7,
                "forks": 2,
                "archived": False,
                "updated_at": "2026-01-02T03:04:05Z",
                "url": "https://github.com/octo/demo",
            }
        ],
    }


def test_no_matches_gives_an_empty_list(monkeypatch):
    use_fake_github(monkeypatch, reply_with(answer([])))

    assert run(github_client.search_repositories("nothing")) == {"total_count": 0, "repositories": []}


def test_searches_the_repositories_endpoint_for_public_repos_only(monkeypatch):
    seen = capture(monkeypatch)

    run(github_client.search_repositories("  mcp server  "))

    assert seen[0].url.path == "/search/repositories"
    assert seen[0].url.params["q"] == "mcp server is:public"
    assert seen[0].url.params["per_page"] == "10"


def test_limit_becomes_per_page(monkeypatch):
    seen = capture(monkeypatch)

    run(github_client.search_repositories("x", limit=25))

    assert seen[0].url.params["per_page"] == "25"


@pytest.mark.parametrize("sort, expected", [
    ("best_match", {}),
    ("stars", {"sort": "stars", "order": "desc"}),
    ("forks", {"sort": "forks", "order": "desc"}),
    ("updated", {"sort": "updated", "order": "desc"}),
    (" STARS ", {"sort": "stars", "order": "desc"}),
])
def test_sort_options(monkeypatch, sort, expected):
    seen = capture(monkeypatch)

    run(github_client.search_repositories("x", sort=sort))

    params = seen[0].url.params
    assert params.get("sort") == expected.get("sort")
    assert params.get("order") == expected.get("order")


def test_useful_filters_are_allowed(monkeypatch):
    seen = capture(monkeypatch)

    run(github_client.search_repositories("language:python stars:>100 topic:mcp user:octo"))

    assert seen[0].url.params["q"].startswith("language:python stars:>100 topic:mcp user:octo")


def test_a_private_repo_in_the_answer_is_dropped(monkeypatch):
    items = [make_item("open-one"), make_item("secret-one", private=True)]
    use_fake_github(monkeypatch, reply_with(answer(items)))

    result = run(github_client.search_repositories("x"))

    assert [repo["full_name"] for repo in result["repositories"]] == ["octo/open-one"]


@pytest.mark.parametrize("bad", ["", "   ", "\n", None, 5, ["a"]])
def test_empty_or_non_text_query_is_refused(monkeypatch, bad):
    seen = capture(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="search text"):
        run(github_client.search_repositories(bad))

    assert seen == []


@pytest.mark.parametrize("bad", ["x is:private", "is:private", "x -is:public", "x IS:private", "a\nis:private"])
def test_is_filter_is_refused_so_private_repos_stay_out(monkeypatch, bad):
    seen = capture(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="is:"):
        run(github_client.search_repositories(bad))

    assert seen == []


def test_very_long_query_is_refused(monkeypatch):
    seen = capture(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="too long"):
        run(github_client.search_repositories("x" * 257))

    assert seen == []


@pytest.mark.parametrize("bad", ["", "popular", None, 3])
def test_unknown_sort_is_refused(monkeypatch, bad):
    seen = capture(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="sort must be"):
        run(github_client.search_repositories("x", sort=bad))

    assert seen == []


@pytest.mark.parametrize("bad", [0, -1, 31, True, "5", None])
def test_bad_limit_is_refused(monkeypatch, bad):
    seen = capture(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="limit must be between 1 and 30"):
        run(github_client.search_repositories("x", limit=bad))

    assert seen == []
