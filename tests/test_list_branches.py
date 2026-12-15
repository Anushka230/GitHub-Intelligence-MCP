# offline tests, fake GitHub responses

import asyncio

import httpx
import pytest

import github_client

REAL_ASYNC_CLIENT = httpx.AsyncClient


def make_branch(name, protected=False):
    return {
        "name": name,
        "protected": protected,
        "commit": {"sha": "abcdef0123456789abcdef0123456789abcdef01", "url": "https://example.test"},
    }


def branches(prefix, start, count):
    return [make_branch(f"{prefix}-{n}") for n in range(start, start + count)]


def use_fake_github(monkeypatch, handler):
    def fake_client(**kwargs):
        return REAL_ASYNC_CLIENT(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(github_client.httpx, "AsyncClient", fake_client)


def run(coro):
    return asyncio.run(coro)


def reply_with(items):
    return lambda request: httpx.Response(200, json=items)


def serve_pages(monkeypatch, pages):
    # returns the list of page numbers that were requested
    asked = []

    def handler(request):
        page = int(request.url.params.get("page", "1"))
        asked.append(page)
        items = pages[page - 1] if page <= len(pages) else []
        return httpx.Response(200, json=items)

    use_fake_github(monkeypatch, handler)
    return asked


def names(result):
    return [branch["name"] for branch in result]


def test_returns_clean_branch_fields(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_branch("main", protected=True)]))

    result = run(github_client.list_branches("octo", "demo"))

    assert result == [{"name": "main", "protected": True, "sha": "abcdef0"}]


def test_keeps_the_order_github_sends(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_branch("a"), make_branch("b"), make_branch("c")]))

    assert names(run(github_client.list_branches("octo", "demo"))) == ["a", "b", "c"]


def test_repo_with_no_branches_gives_empty_list(monkeypatch):
    use_fake_github(monkeypatch, reply_with([]))

    assert run(github_client.list_branches("octo", "demo")) == []


def test_limit_caps_the_result(monkeypatch):
    use_fake_github(monkeypatch, reply_with(branches("b", 1, 20)))

    result = run(github_client.list_branches("octo", "demo", limit=5))

    assert names(result) == ["b-1", "b-2", "b-3", "b-4", "b-5"]


def test_search_matches_part_of_the_name_ignoring_case(monkeypatch):
    items = [make_branch(n) for n in ["main", "fix/Login", "docs", "feature/login-page"]]
    use_fake_github(monkeypatch, reply_with(items))

    result = run(github_client.list_branches("octo", "demo", search="LOGIN"))

    assert names(result) == ["fix/Login", "feature/login-page"]


def test_search_with_no_match_gives_empty_list(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_branch("main"), make_branch("docs")]))

    assert run(github_client.list_branches("octo", "demo", search="nothing")) == []


def test_empty_search_means_no_filter(monkeypatch):
    use_fake_github(monkeypatch, reply_with([make_branch("main"), make_branch("docs")]))

    assert len(run(github_client.list_branches("octo", "demo", search=""))) == 2


def test_search_finds_a_branch_on_the_second_page(monkeypatch):
    page1 = branches("old", 1, 100)
    page2 = [make_branch("old-101"), make_branch("release/login-fix"), make_branch("old-102")]
    asked = serve_pages(monkeypatch, [page1, page2])

    result = run(github_client.list_branches("octo", "demo", search="login"))

    assert names(result) == ["release/login-fix"]
    assert asked == [1, 2]


def test_does_not_ask_for_more_pages_once_limit_is_filled(monkeypatch):
    asked = serve_pages(monkeypatch, [branches("fix", 1, 100), branches("fix", 101, 5)])

    result = run(github_client.list_branches("octo", "demo", limit=3, search="fix"))

    assert len(result) == 3
    assert asked == [1]


def test_stops_when_a_page_is_short(monkeypatch):
    asked = serve_pages(monkeypatch, [branches("x", 1, 40), branches("x", 41, 40)])

    result = run(github_client.list_branches("octo", "demo", limit=100))

    assert len(result) == 40
    assert asked == [1]


def test_gives_up_after_max_pages(monkeypatch):
    asked = []

    def handler(request):
        asked.append(int(request.url.params.get("page", "1")))
        return httpx.Response(200, json=branches("old", 1, 100))  # never matches

    use_fake_github(monkeypatch, handler)

    result = run(github_client.list_branches("octo", "demo", search="login"))

    assert result == []
    assert asked == list(range(1, github_client.MAX_PAGES + 1))


def test_sends_the_right_request(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=[])

    use_fake_github(monkeypatch, handler)
    run(github_client.list_branches("octo", "demo"))

    request = seen[0]
    assert request.url.path == "/repos/octo/demo/branches"
    assert request.url.params["per_page"] == "100"
    assert request.url.params["page"] == "1"


@pytest.mark.parametrize("bad_limit", [0, -1, 101, 1000])
def test_limit_out_of_range_is_rejected(monkeypatch, bad_limit):
    def handler(request):
        raise AssertionError("should not call GitHub for an invalid limit")

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError, match="between 1 and 100"):
        run(github_client.list_branches("octo", "demo", limit=bad_limit))


def test_404_says_not_found(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(404))

    with pytest.raises(github_client.GitHubError, match="octo/missing.*not found"):
        run(github_client.list_branches("octo", "missing"))


def test_rate_limit_is_reported(monkeypatch):
    use_fake_github(
        monkeypatch,
        lambda request: httpx.Response(403, headers={"x-ratelimit-remaining": "0"}),
    )

    with pytest.raises(github_client.GitHubError, match="rate limit"):
        run(github_client.list_branches("octo", "demo"))


def test_error_on_a_later_page_is_reported(monkeypatch):
    def handler(request):
        if request.url.params.get("page", "1") == "1":
            return httpx.Response(200, json=branches("old", 1, 100))
        return httpx.Response(403, headers={"x-ratelimit-remaining": "0"})

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError, match="rate limit"):
        run(github_client.list_branches("octo", "demo", search="login"))


def test_network_failure_is_reported(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("no internet")

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError, match="Could not reach GitHub"):
        run(github_client.list_branches("octo", "demo"))
