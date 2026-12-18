# one audit that runs the same checks against EVERY tool, through the real MCP layer
# (server.py), so a tool added or changed later cannot skip them

import asyncio
from pathlib import Path

import httpx
import pytest
from mcp import Client

import github_client
import server
from fake_github import use_fake_github

SECRET = "ghp_THIS_IS_A_FAKE_TOKEN_FOR_TESTS_123456"

# valid arguments for every tool that talks to GitHub
TOOLS = {
    "get_repository_details": {"owner": "octo", "repo": "demo"},
    "list_issues": {"owner": "octo", "repo": "demo"},
    "get_commits": {"owner": "octo", "repo": "demo"},
    "get_branches": {"owner": "octo", "repo": "demo"},
    "search_issues": {"owner": "octo", "repo": "demo", "query": "bug"},
    "get_issue_counts": {"owner": "octo", "repo": "demo"},
    "get_issue_details": {"owner": "octo", "repo": "demo", "number": 1},
    "get_pull_requests": {"owner": "octo", "repo": "demo"},
    "get_pull_request_details": {"owner": "octo", "repo": "demo", "number": 1},
    "get_pull_request_files": {"owner": "octo", "repo": "demo", "number": 1},
    "get_commit_details": {"owner": "octo", "repo": "demo"},
    "search_code": {"owner": "octo", "repo": "demo", "query": "needle"},
    "get_file_content": {"owner": "octo", "repo": "demo", "path": "a.txt"},
    "get_issues_by_label": {"owner": "octo", "repo": "demo", "label": "bug"},
    "get_issues_by_assignee": {"owner": "octo", "repo": "demo", "assignee": "bob"},
    "get_old_issues": {"owner": "octo", "repo": "demo"},
    "get_repositories": {"owner": "octo"},
    "search_repositories": {"query": "mcp"},
    "get_repository_languages": {"owner": "octo", "repo": "demo"},
    "list_my_repos": {},
}
WITH_REPO = [name for name, args in TOOLS.items() if "repo" in args]
WITH_OWNER = [name for name, args in TOOLS.items() if "owner" in args]
README = (Path(__file__).parent.parent / "README.md").read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def fake_token(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", SECRET)


def call(name, arguments):
    async def go():
        async with Client(server.mcp) as client:
            return await client.call_tool(name, arguments)

    return asyncio.run(go())


def text_of(result):
    return "\n".join(block.text for block in result.content)


def answer_with(monkeypatch, status=None, headers=None, error=None):
    # every request gets the same answer, and every request is remembered
    seen = []

    def handler(request):
        seen.append(request)
        if error is not None:
            raise error
        return httpx.Response(status, headers=headers or {})

    use_fake_github(monkeypatch, handler)
    return seen


# ---- the audit table itself ----

def test_every_tool_of_the_server_is_in_the_audit():
    async def names():
        async with Client(server.mcp) as client:
            return {tool.name for tool in (await client.list_tools()).tools}

    # hello needs no GitHub, every other tool must be audited here
    assert asyncio.run(names()) - {"hello"} == set(TOOLS)


def test_every_tool_has_a_real_description_for_the_model():
    async def descriptions():
        async with Client(server.mcp) as client:
            return {t.name: t.description or "" for t in (await client.list_tools()).tools}

    for name, description in asyncio.run(descriptions()).items():
        assert len(description) > 30, name


def test_every_tool_is_listed_in_the_readme():
    async def names():
        async with Client(server.mcp) as client:
            return [tool.name for tool in (await client.list_tools()).tools]

    for name in asyncio.run(names()):
        assert f"`{name}(" in README, f"{name} is missing from the tools table in README.md"


# ---- input validation ----

BAD_NAMES = [
    "a/b", "..", ".", "", "a b", "x?y=1", "x#y", "a%2Fb", "a\\b", "a\nb", "a;b", "x" * 101,
    "../user", "octo/../../user", "octo\n", "\tocto", "octo ", "octo\x00", "ünï", "🙂",
]


@pytest.mark.parametrize("tool", WITH_OWNER)
@pytest.mark.parametrize("bad", BAD_NAMES)
def test_unsafe_owner_is_refused_before_any_request(monkeypatch, tool, bad):
    seen = answer_with(monkeypatch, status=404)

    result = call(tool, {**TOOLS[tool], "owner": bad})

    assert result.is_error
    assert seen == [], f"{tool} sent a request for owner {bad!r}"


@pytest.mark.parametrize("tool", WITH_REPO)
@pytest.mark.parametrize("bad", BAD_NAMES)
def test_unsafe_repo_is_refused_before_any_request(monkeypatch, tool, bad):
    seen = answer_with(monkeypatch, status=404)

    result = call(tool, {**TOOLS[tool], "repo": bad})

    assert result.is_error
    assert seen == [], f"{tool} sent a request for repo {bad!r}"


@pytest.mark.parametrize("name", [".github", "my-repo", "my_repo.js", "Hello-World", "a", "x" * 100])
def test_real_looking_names_are_still_accepted(monkeypatch, name):
    seen = answer_with(monkeypatch, status=404)

    call("get_repository_details", {"owner": name, "repo": name})

    assert len(seen) == 1


# ---- limits ----

WITH_LIMIT = ["list_issues", "get_commits", "get_branches", "search_issues",
              "get_pull_requests", "get_repositories", "list_my_repos", "search_repositories",
              "get_issues_by_label", "get_issues_by_assignee", "get_old_issues",
              "get_pull_request_files", "get_commit_details", "search_code"]


@pytest.mark.parametrize("tool", WITH_LIMIT)
@pytest.mark.parametrize("bad", [0, -1, 10_000])
def test_limit_out_of_range_is_refused_before_any_request(monkeypatch, tool, bad):
    seen = answer_with(monkeypatch, status=404)

    result = call(tool, {**TOOLS[tool], "limit": bad})

    assert result.is_error
    assert "limit must be between 1 and" in text_of(result)
    assert seen == []


@pytest.mark.parametrize("tool", WITH_LIMIT)
@pytest.mark.parametrize("bad", [True, False, "5", 2.5, None])
def test_limit_must_be_a_real_whole_number_when_called_directly(monkeypatch, tool, bad):
    # the MCP layer converts some of these before our code runs, the client must not rely on that
    seen = answer_with(monkeypatch, status=404)

    with pytest.raises(github_client.GitHubError, match="limit must be between 1 and"):
        asyncio.run(getattr(github_client, tool)(**{**TOOLS[tool], "limit": bad}))

    assert seen == []


# ---- errors from GitHub: the same for every tool ----

@pytest.mark.parametrize("tool", TOOLS)
def test_rejected_token_message_never_contains_the_token(monkeypatch, tool):
    answer_with(monkeypatch, status=401)

    result = call(tool, TOOLS[tool])

    assert result.is_error
    assert "token" in text_of(result).lower()
    assert SECRET not in text_of(result)


@pytest.mark.parametrize("tool", TOOLS)
def test_rate_limit_is_explained(monkeypatch, tool):
    answer_with(monkeypatch, status=403, headers={"x-ratelimit-remaining": "0"})

    result = call(tool, TOOLS[tool])

    assert result.is_error
    assert "rate limit" in text_of(result).lower()


@pytest.mark.parametrize("tool", TOOLS)
def test_429_is_also_a_rate_limit(monkeypatch, tool):
    answer_with(monkeypatch, status=429)

    result = call(tool, TOOLS[tool])

    assert result.is_error
    assert "rate limit" in text_of(result).lower()


@pytest.mark.parametrize("tool", TOOLS)
def test_missing_repository_or_account_is_explained(monkeypatch, tool):
    answer_with(monkeypatch, status=404)

    result = call(tool, TOOLS[tool])

    message = text_of(result).lower()
    assert result.is_error
    assert "not found" in message or "could not find" in message


@pytest.mark.parametrize("tool", TOOLS)
def test_server_errors_are_reported_without_the_token(monkeypatch, tool):
    answer_with(monkeypatch, status=500)

    result = call(tool, TOOLS[tool])

    assert result.is_error
    assert "500" in text_of(result)
    assert SECRET not in text_of(result)


@pytest.mark.parametrize("tool", TOOLS)
def test_network_failure_is_reported_without_the_token(monkeypatch, tool):
    answer_with(monkeypatch, error=httpx.ConnectError("no internet"))

    result = call(tool, TOOLS[tool])

    assert result.is_error
    assert "could not reach github" in text_of(result).lower()
    assert SECRET not in text_of(result)


# ---- read only, and where the token goes ----

@pytest.mark.parametrize("tool", TOOLS)
def test_only_get_requests_to_the_github_api(monkeypatch, tool):
    seen = answer_with(monkeypatch, status=404)

    call(tool, TOOLS[tool])

    assert seen, f"{tool} made no request"
    for request in seen:
        assert request.method == "GET"
        assert request.url.host == "api.github.com"
        assert request.url.scheme == "https"


@pytest.mark.parametrize("tool", TOOLS)
def test_token_is_sent_only_in_the_authorization_header(monkeypatch, tool):
    seen = answer_with(monkeypatch, status=404)

    call(tool, TOOLS[tool])

    for request in seen:
        assert request.headers["authorization"] == f"Bearer {SECRET}"
        assert SECRET not in str(request.url)


# these two refuse to run without a token
NEED_A_TOKEN = ["list_my_repos", "search_code"]


@pytest.mark.parametrize("tool", [t for t in TOOLS if t not in NEED_A_TOKEN])
def test_without_a_token_no_authorization_header_is_sent(monkeypatch, tool):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    seen = answer_with(monkeypatch, status=404)

    call(tool, TOOLS[tool])

    assert seen
    assert all("authorization" not in request.headers for request in seen)


def test_the_client_has_one_place_that_makes_requests_and_never_follows_redirects():
    # a redirect to another host would carry the token with it
    source = Path(github_client.__file__).read_text(encoding="utf-8")

    assert source.count("await client.get(") == 1
    for method in (".post(", ".put(", ".patch(", ".delete(", "client.request(", "client.send("):
        assert method not in source
    assert "follow_redirects=True" not in source
