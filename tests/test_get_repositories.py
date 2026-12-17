# offline tests for get_repositories, fake GitHub responses

import httpx
import pytest

import github_client
from fake_github import reply_with, run, serve_pages, use_fake_github


def make_repo(name, private=False, **extra):
    repo = {
        "name": name,
        "description": f"{name} description",
        "language": "Python",
        "stargazers_count": 5,
        "private": private,
        "fork": False,
        "archived": False,
        "updated_at": "2026-01-02T03:04:05Z",
        "html_url": f"https://github.com/octo/{name}",
    }
    repo.update(extra)
    return repo


def repos(prefix, start, count):
    return [make_repo(f"{prefix}{n}") for n in range(start, start + count)]


def names(result):
    return [repo["name"] for repo in result]


def capture_request(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=[])

    use_fake_github(monkeypatch, handler)
    return seen


def forbid_network(monkeypatch):
    def handler(request):
        raise AssertionError("should not call GitHub for invalid input")

    use_fake_github(monkeypatch, handler)


def test_returns_clean_repo_fields(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_repo("demo", stargazers_count=42, fork=True)]))

    result = run(github_client.get_repositories("octo"))

    assert result == [
        {
            "name": "demo",
            "description": "demo description",
            "language": "Python",
            "stars": 42,
            "private": False,
            "fork": True,
            "archived": False,
            "updated_at": "2026-01-02T03:04:05Z",
            "url": "https://github.com/octo/demo",
        }
    ]


def test_missing_description_and_language_stay_none(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_repo("demo", description=None, language=None)]))

    result = run(github_client.get_repositories("octo"))

    assert result[0]["description"] is None
    assert result[0]["language"] is None


def test_account_without_repos_gives_empty_list(monkeypatch):
    use_fake_github(monkeypatch, reply_with([]))

    assert run(github_client.get_repositories("octo")) == []


def test_works_without_a_token(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    seen = capture_request(monkeypatch)

    run(github_client.get_repositories("octo"))

    assert "authorization" not in seen[0].headers


def test_sends_the_right_request(monkeypatch):
    seen = capture_request(monkeypatch)

    run(github_client.get_repositories("octo"))

    request = seen[0]
    assert request.method == "GET"
    assert request.url.path == "/users/octo/repos"
    assert dict(request.url.params) == {
        "type": "owner",
        "sort": "updated",
        "direction": "desc",
        "per_page": "100",
        "page": "1",
    }


@pytest.mark.parametrize(
    "sort, github_sort, direction",
    [("updated", "updated", "desc"), ("created", "created", "desc"), ("pushed", "pushed", "desc"), ("name", "full_name", "asc")],
)
def test_sort_is_sent_to_github(monkeypatch, sort, github_sort, direction):
    seen = capture_request(monkeypatch)

    run(github_client.get_repositories("octo", sort=sort))

    assert seen[0].url.params["sort"] == github_sort
    assert seen[0].url.params["direction"] == direction


def test_sort_ignores_capitals_and_spaces(monkeypatch):
    seen = capture_request(monkeypatch)

    run(github_client.get_repositories("octo", sort="  Created "))

    assert seen[0].url.params["sort"] == "created"


@pytest.mark.parametrize("bad_sort", ["stars", "", "random", None, 5])
def test_unknown_sort_is_rejected_without_calling_github(monkeypatch, bad_sort):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="sort must be"):
        run(github_client.get_repositories("octo", sort=bad_sort))


@pytest.mark.parametrize("bad_owner", ["", "a b", "../etc", "octo/cat", "x?y=1", "a;b", None, 5])
def test_owner_must_look_like_a_name(monkeypatch, bad_owner):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="plain name"):
        run(github_client.get_repositories(bad_owner))


def test_normal_names_with_dots_dashes_underscores_are_fine(monkeypatch):
    seen = capture_request(monkeypatch)

    run(github_client.get_repositories("my-org_1.x"))

    assert seen[0].url.path == "/users/my-org_1.x/repos"


@pytest.mark.parametrize("bad_limit", [0, -1, 101, 1000])
def test_limit_out_of_range_is_rejected(monkeypatch, bad_limit):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="limit must be between 1 and 100"):
        run(github_client.get_repositories("octo", limit=bad_limit))


def test_limit_caps_the_result(monkeypatch):
    use_fake_github(monkeypatch, reply_with(repos("r", 1, 10)))

    assert len(run(github_client.get_repositories("octo", limit=3))) == 3


def test_private_repos_are_dropped_even_if_github_sends_them(monkeypatch):
    items = [make_repo("open-one"), make_repo("secret-one", private=True)]
    use_fake_github(monkeypatch, reply_with(items))

    result = run(github_client.get_repositories("octo"))

    assert names(result) == ["open-one"]
    assert "secret-one" not in str(result)


def test_next_page_is_used_when_private_repos_fill_the_first(monkeypatch):
    page1 = [make_repo(f"p{n}", private=True) for n in range(100)]
    page2 = repos("q", 1, 3)
    asked = serve_pages(monkeypatch, [page1, page2])

    result = run(github_client.get_repositories("octo", limit=3))

    assert names(result) == ["q1", "q2", "q3"]
    assert asked == [1, 2]


def test_does_not_ask_for_more_pages_once_limit_is_filled(monkeypatch):
    asked = serve_pages(monkeypatch, [repos("a", 1, 100), repos("b", 1, 100)])

    result = run(github_client.get_repositories("octo", limit=100))

    assert len(result) == 100
    assert asked == [1]


def test_repos_keep_their_order_across_pages(monkeypatch):
    # the first page is full but 2 of its repos are private, so a second page is needed
    page1 = repos("a", 1, 98) + [make_repo("hidden1", private=True), make_repo("hidden2", private=True)]
    page2 = repos("b", 1, 5)
    asked = serve_pages(monkeypatch, [page1, page2])

    result = run(github_client.get_repositories("octo", limit=100))

    assert len(result) == 100
    assert names(result)[:2] == ["a1", "a2"]
    assert names(result)[96:] == ["a97", "a98", "b1", "b2"]
    assert asked == [1, 2]


def test_stops_when_a_page_is_short(monkeypatch):
    asked = serve_pages(monkeypatch, [repos("a", 1, 7), repos("b", 1, 7)])

    result = run(github_client.get_repositories("octo", limit=50))

    assert len(result) == 7
    assert asked == [1]


def test_gives_up_after_max_pages(monkeypatch):
    # every page is full of private repos, so nothing is ever found
    full_private = [make_repo(f"p{n}", private=True) for n in range(100)]
    asked = serve_pages(monkeypatch, [full_private] * 10)

    result = run(github_client.get_repositories("octo", limit=5))

    assert result == []
    assert asked == list(range(1, github_client.MAX_PAGES + 1))


def test_missing_account_says_user_or_organization_not_found(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(404))

    with pytest.raises(github_client.GitHubError) as problem:
        run(github_client.get_repositories("nobody"))

    assert str(problem.value) == "User or organization 'nobody' was not found."


def test_rate_limit_is_reported(monkeypatch):
    use_fake_github(
        monkeypatch,
        lambda request: httpx.Response(403, headers={"x-ratelimit-remaining": "0"}),
    )

    with pytest.raises(github_client.GitHubError, match="rate limit"):
        run(github_client.get_repositories("octo"))


def test_rejected_token_gets_a_clear_message(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "fake-token-value")
    use_fake_github(monkeypatch, lambda request: httpx.Response(401))

    with pytest.raises(github_client.GitHubError) as problem:
        run(github_client.get_repositories("octo"))

    assert "token" in str(problem.value)
    assert "fake-token-value" not in str(problem.value)


def test_error_on_a_later_page_is_reported(monkeypatch):
    def handler(request):
        if request.url.params["page"] == "1":
            return httpx.Response(200, json=[make_repo(f"p{n}", private=True) for n in range(100)])
        return httpx.Response(500)

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError, match="500"):
        run(github_client.get_repositories("octo", limit=5))


def test_network_failure_is_reported(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("no internet")

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError, match="Could not reach GitHub"):
        run(github_client.get_repositories("octo"))
