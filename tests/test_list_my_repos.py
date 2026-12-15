# offline tests, fake GitHub responses

import asyncio

import httpx
import pytest

import github_client

REAL_ASYNC_CLIENT = httpx.AsyncClient
TOKEN = "test-token-abc123"


@pytest.fixture(autouse=True)
def fake_token(monkeypatch):
    # never use the real token from .env in tests
    monkeypatch.setenv("GITHUB_TOKEN", TOKEN)


def make_repo(name, private=False, **extra):
    repo = {
        "name": name,
        "html_url": f"https://github.com/octo/{name}",
        "description": f"About {name}",
        "language": "Python",
        "stargazers_count": 3,
        "private": private,
        "fork": False,
        "archived": False,
        "updated_at": "2026-12-01T00:00:00Z",
    }
    repo.update(extra)
    return repo


def repos(prefix, start, count, private=False):
    return [make_repo(f"{prefix}-{n}", private=private) for n in range(start, start + count)]


def use_fake_github(monkeypatch, handler):
    def fake_client(**kwargs):
        return REAL_ASYNC_CLIENT(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(github_client.httpx, "AsyncClient", fake_client)


def run(coro):
    return asyncio.run(coro)


def reply_with(items):
    return lambda request: httpx.Response(200, json=items)


def capture_request(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=[])

    use_fake_github(monkeypatch, handler)
    return seen


def forbid_network(monkeypatch):
    def handler(request):
        raise AssertionError("should not call GitHub")

    use_fake_github(monkeypatch, handler)


def serve_pages(monkeypatch, pages):
    asked = []

    def handler(request):
        page = int(request.url.params.get("page", "1"))
        asked.append(page)
        items = pages[page - 1] if page <= len(pages) else []
        return httpx.Response(200, json=items)

    use_fake_github(monkeypatch, handler)
    return asked


def names(result):
    return [repo["name"] for repo in result]


def test_returns_clean_repo_fields(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_repo("demo")]))

    result = run(github_client.list_my_repos())

    assert result == [
        {
            "name": "demo",
            "description": "About demo",
            "language": "Python",
            "stars": 3,
            "private": False,
            "fork": False,
            "archived": False,
            "updated_at": "2026-12-01T00:00:00Z",
            "url": "https://github.com/octo/demo",
        }
    ]


def test_missing_description_and_language_stay_none(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_repo("demo", description=None, language=None)]))

    result = run(github_client.list_my_repos())

    assert result[0]["description"] is None
    assert result[0]["language"] is None


def test_no_repos_gives_empty_list(monkeypatch):
    use_fake_github(monkeypatch, reply_with([]))

    assert run(github_client.list_my_repos()) == []


# ---- privacy ----

def test_default_asks_github_for_public_repos_only(monkeypatch):
    seen = capture_request(monkeypatch)
    run(github_client.list_my_repos())

    request = seen[0]
    assert request.url.path == "/user/repos"
    assert request.url.params["visibility"] == "public"
    assert request.url.params["affiliation"] == "owner"
    assert request.url.params["sort"] == "updated"


def test_include_private_asks_github_for_all_repos(monkeypatch):
    seen = capture_request(monkeypatch)
    run(github_client.list_my_repos(include_private=True))

    assert seen[0].url.params["visibility"] == "all"


def test_default_drops_private_repos_even_if_github_sends_them(monkeypatch):
    items = [make_repo("open-1"), make_repo("secret", private=True), make_repo("open-2")]
    use_fake_github(monkeypatch, reply_with(items))

    result = run(github_client.list_my_repos())

    assert names(result) == ["open-1", "open-2"]
    assert all(repo["private"] is False for repo in result)


def test_include_private_keeps_private_repos(monkeypatch):
    items = [make_repo("open-1"), make_repo("secret", private=True)]
    use_fake_github(monkeypatch, reply_with(items))

    result = run(github_client.list_my_repos(include_private=True))

    assert names(result) == ["open-1", "secret"]


def test_include_private_must_be_exactly_true(monkeypatch):
    # a sloppy model might send the text "false" or "yes", that must not unlock private repos
    use_fake_github(monkeypatch, reply_with([make_repo("secret", private=True)]))

    for value in ("false", "yes", 1, "true"):
        assert run(github_client.list_my_repos(include_private=value)) == []


def test_private_repo_names_never_appear_in_default_result(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_repo("very-secret-name", private=True)]))

    assert "very-secret-name" not in str(run(github_client.list_my_repos()))


# ---- token ----

def test_missing_token_is_reported_without_calling_github(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN")
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="GITHUB_TOKEN"):
        run(github_client.list_my_repos())


def test_blank_token_is_reported_without_calling_github(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "   ")
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="GITHUB_TOKEN"):
        run(github_client.list_my_repos())


def test_rejected_token_gets_a_clear_message_without_leaking_it(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(401))

    with pytest.raises(github_client.GitHubError, match="token") as error:
        run(github_client.list_my_repos())

    assert TOKEN not in str(error.value)


def test_token_is_sent_to_github(monkeypatch):
    seen = capture_request(monkeypatch)
    run(github_client.list_my_repos())

    assert seen[0].headers["authorization"] == f"Bearer {TOKEN}"


# ---- limit and pages ----

def test_limit_caps_the_result(monkeypatch):
    use_fake_github(monkeypatch, reply_with(repos("r", 1, 20)))

    assert len(run(github_client.list_my_repos(limit=5))) == 5


@pytest.mark.parametrize("bad_limit", [0, -1, 101, 1000])
def test_limit_out_of_range_is_rejected(monkeypatch, bad_limit):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="between 1 and 100"):
        run(github_client.list_my_repos(limit=bad_limit))


def test_asks_for_a_full_page_at_a_time(monkeypatch):
    seen = capture_request(monkeypatch)
    run(github_client.list_my_repos())

    assert seen[0].url.params["per_page"] == "100"
    assert seen[0].url.params["page"] == "1"


def test_next_page_is_used_when_private_repos_fill_the_first(monkeypatch):
    page1 = [make_repo("open-1")] + repos("secret", 1, 99, private=True)
    page2 = repos("open", 2, 3)
    asked = serve_pages(monkeypatch, [page1, page2])

    result = run(github_client.list_my_repos(limit=3))

    assert names(result) == ["open-1", "open-2", "open-3"]
    assert asked == [1, 2]


def test_does_not_ask_for_more_pages_once_limit_is_filled(monkeypatch):
    asked = serve_pages(monkeypatch, [repos("r", 1, 100), repos("r", 101, 5)])

    run(github_client.list_my_repos(limit=3))

    assert asked == [1]


def test_stops_when_a_page_is_short(monkeypatch):
    asked = serve_pages(monkeypatch, [repos("r", 1, 40), repos("r", 41, 40)])

    result = run(github_client.list_my_repos(limit=100))

    assert len(result) == 40
    assert asked == [1]


def test_gives_up_after_max_pages(monkeypatch):
    asked = []

    def handler(request):
        asked.append(int(request.url.params.get("page", "1")))
        return httpx.Response(200, json=repos("secret", 1, 100, private=True))

    use_fake_github(monkeypatch, handler)

    assert run(github_client.list_my_repos()) == []
    assert asked == list(range(1, github_client.MAX_PAGES + 1))


# ---- errors ----

def test_rate_limit_is_reported(monkeypatch):
    use_fake_github(
        monkeypatch,
        lambda request: httpx.Response(403, headers={"x-ratelimit-remaining": "0"}),
    )

    with pytest.raises(github_client.GitHubError, match="rate limit"):
        run(github_client.list_my_repos())


def test_error_on_a_later_page_is_reported(monkeypatch):
    def handler(request):
        if request.url.params.get("page", "1") == "1":
            return httpx.Response(200, json=repos("secret", 1, 100, private=True))
        return httpx.Response(403, headers={"x-ratelimit-remaining": "0"})

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError, match="rate limit"):
        run(github_client.list_my_repos())


def test_network_failure_is_reported(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("no internet")

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError, match="Could not reach GitHub"):
        run(github_client.list_my_repos())
