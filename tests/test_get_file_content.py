# offline tests for get_file_content, fake GitHub responses

import base64

import httpx
import pytest

import github_client
from fake_github import run, use_fake_github


def file_payload(content="print('hi')\n", path="src/app.py", **extra):
    raw = content if isinstance(content, bytes) else content.encode("utf-8")
    payload = {
        "type": "file",
        "encoding": "base64",
        "size": len(raw),
        "name": path.split("/")[-1],
        "path": path,
        # like GitHub: base64 with a line break every 60 characters or so
        "content": base64.encodebytes(raw).decode("ascii"),
        "html_url": f"https://github.com/octo/demo/blob/main/{path}",
    }
    payload.update(extra)
    return payload


def entry(name, kind="file", size=10, directory="docs"):
    return {"name": name, "path": f"{directory}/{name}", "type": kind, "size": size}


def serve(monkeypatch, contents=None, contents_status=200, repo_status=200):
    # one fake GitHub: the contents url and the repo url can answer differently
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.path.startswith("/repos/octo/demo/contents"):
            if contents_status == 200:
                return httpx.Response(200, json=contents if contents is not None else file_payload())
            return httpx.Response(contents_status, json={"message": "Not Found"})
        return httpx.Response(repo_status, json={"full_name": "octo/demo"})

    use_fake_github(monkeypatch, handler)
    return seen


def forbid_network(monkeypatch):
    def handler(request):
        raise AssertionError("should not call GitHub for invalid input")

    use_fake_github(monkeypatch, handler)


# ---- files ----

def test_returns_the_text_of_a_file(monkeypatch):
    serve(monkeypatch, file_payload("print('hi')\n"))

    result = run(github_client.get_file_content("octo", "demo", "src/app.py"))

    assert result == {
        "type": "file",
        "path": "src/app.py",
        "size": 12,
        "url": "https://github.com/octo/demo/blob/main/src/app.py",
        "content": "print('hi')\n",
        "truncated": False,
    }


def test_base64_with_line_breaks_and_non_ascii_text_is_decoded(monkeypatch):
    text = ("Línea con acentos, ñ, € y emoji 🎉\n" * 40)
    serve(monkeypatch, file_payload(text))

    result = run(github_client.get_file_content("octo", "demo", "notes.txt"))

    assert result["content"] == text[: github_client.MAX_FILE_CHARS]


def test_empty_file_gives_empty_text(monkeypatch):
    serve(monkeypatch, file_payload(""))

    result = run(github_client.get_file_content("octo", "demo", "empty.txt"))

    assert result["content"] == ""
    assert result["size"] == 0
    assert result["truncated"] is False


def test_long_file_is_cut_and_says_so_but_keeps_the_real_size(monkeypatch):
    limit = github_client.MAX_FILE_CHARS
    serve(monkeypatch, file_payload("x" * (limit + 500)))

    result = run(github_client.get_file_content("octo", "demo", "big.txt"))

    assert result["content"] == "x" * limit
    assert result["truncated"] is True
    assert result["size"] == limit + 500


def test_size_is_the_size_in_bytes_not_in_characters(monkeypatch):
    # "é" is one character but two bytes, GitHub reports bytes
    serve(monkeypatch, file_payload("é" * 100))

    result = run(github_client.get_file_content("octo", "demo", "accents.txt"))

    assert len(result["content"]) == 100
    assert result["size"] == 200


def test_file_of_exactly_the_limit_is_not_cut(monkeypatch):
    limit = github_client.MAX_FILE_CHARS
    serve(monkeypatch, file_payload("y" * limit))

    result = run(github_client.get_file_content("octo", "demo", "exact.txt"))

    assert result["content"] == "y" * limit
    assert result["truncated"] is False


def test_binary_file_is_refused_instead_of_returning_garbage(monkeypatch):
    serve(monkeypatch, file_payload(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR", path="logo.png"))

    with pytest.raises(github_client.GitHubError, match="binary"):
        run(github_client.get_file_content("octo", "demo", "logo.png"))


def test_file_that_is_not_utf8_text_is_refused(monkeypatch):
    serve(monkeypatch, file_payload(b"caf\xe9 au lait", path="old.txt"))

    with pytest.raises(github_client.GitHubError, match="not UTF-8 text"):
        run(github_client.get_file_content("octo", "demo", "old.txt"))


def test_file_over_the_size_limit_is_refused_without_reading_it(monkeypatch):
    # for big files GitHub sends no content at all and encoding "none"
    payload = file_payload("", path="huge.log")
    payload.update(size=github_client.MAX_FILE_BYTES + 1, encoding="none", content="")
    serve(monkeypatch, payload)

    with pytest.raises(github_client.GitHubError, match="too large"):
        run(github_client.get_file_content("octo", "demo", "huge.log"))


def test_unknown_encoding_is_reported(monkeypatch):
    serve(monkeypatch, file_payload("abc", encoding="rot13"))

    with pytest.raises(github_client.GitHubError, match="encoding"):
        run(github_client.get_file_content("octo", "demo", "a.txt"))


# ---- directories ----

def test_directory_gives_a_list_of_entries(monkeypatch):
    listing = [entry("guide.md", "file", 120), entry("images", "dir", 0), entry("run.sh", "file", 40)]
    serve(monkeypatch, listing)

    result = run(github_client.get_file_content("octo", "demo", "docs"))

    assert result == {
        "type": "directory",
        "path": "docs",
        "entries": [
            {"name": "guide.md", "type": "file", "size": 120},
            {"name": "images", "type": "directory", "size": 0},
            {"name": "run.sh", "type": "file", "size": 40},
        ],
        "entry_count": 3,
        "truncated": False,
    }


def test_empty_path_lists_the_repository_root(monkeypatch):
    seen = serve(monkeypatch, [entry("README.md", directory="")])

    result = run(github_client.get_file_content("octo", "demo"))

    assert seen[0].url.path == "/repos/octo/demo/contents"
    assert result["type"] == "directory"
    assert result["path"] == ""


def test_long_directory_is_cut_but_the_real_count_is_kept(monkeypatch):
    many = [entry(f"f{n}.txt") for n in range(github_client.MAX_DIR_ENTRIES + 25)]
    serve(monkeypatch, many)

    result = run(github_client.get_file_content("octo", "demo", "docs"))

    assert len(result["entries"]) == github_client.MAX_DIR_ENTRIES
    assert result["entry_count"] == github_client.MAX_DIR_ENTRIES + 25
    assert result["truncated"] is True
    assert result["entries"][0]["name"] == "f0.txt"


def test_symlinks_and_submodules_in_a_listing_keep_their_type(monkeypatch):
    serve(monkeypatch, [entry("link", "symlink", 5), entry("vendor", "submodule", 0)])

    result = run(github_client.get_file_content("octo", "demo", "docs"))

    assert [e["type"] for e in result["entries"]] == ["symlink", "submodule"]


# ---- other kinds of path ----

def test_a_symlink_is_refused_clearly(monkeypatch):
    serve(monkeypatch, {"type": "symlink", "target": "../real.txt", "path": "link.txt"})

    with pytest.raises(github_client.GitHubError) as problem:
        run(github_client.get_file_content("octo", "demo", "link.txt"))

    assert str(problem.value) == "'link.txt' is a symlink to '../real.txt', not a file."


def test_a_submodule_is_refused_clearly(monkeypatch):
    serve(monkeypatch, {"type": "submodule", "path": "vendor/lib", "submodule_git_url": "https://example.test/x.git"})

    with pytest.raises(github_client.GitHubError) as problem:
        run(github_client.get_file_content("octo", "demo", "vendor/lib"))

    assert str(problem.value) == "'vendor/lib' is a submodule (another repository), not a file."


def test_a_kind_of_path_the_tool_does_not_know_is_refused(monkeypatch):
    serve(monkeypatch, {"type": "something-new", "path": "x"})

    with pytest.raises(github_client.GitHubError) as problem:
        run(github_client.get_file_content("octo", "demo", "x"))

    assert str(problem.value) == "'x' is a something-new, which this tool can't read."


# ---- the request ----

def test_sends_one_get_request_to_the_contents_url(monkeypatch):
    seen = serve(monkeypatch)

    run(github_client.get_file_content("octo", "demo", "src/app.py"))

    assert len(seen) == 1
    assert seen[0].method == "GET"
    assert seen[0].url.path == "/repos/octo/demo/contents/src/app.py"
    assert "ref" not in seen[0].url.params


def test_ref_is_sent_as_a_parameter(monkeypatch):
    seen = serve(monkeypatch)

    run(github_client.get_file_content("octo", "demo", "src/app.py", ref="feature/x-1"))

    assert seen[0].url.params["ref"] == "feature/x-1"


def test_empty_ref_means_the_default_branch(monkeypatch):
    seen = serve(monkeypatch)

    run(github_client.get_file_content("octo", "demo", "src/app.py", ref=""))

    assert "ref" not in seen[0].url.params


def test_slashes_around_the_path_are_ignored(monkeypatch):
    seen = serve(monkeypatch)

    run(github_client.get_file_content("octo", "demo", "/src/app.py/"))

    assert seen[0].url.path == "/repos/octo/demo/contents/src/app.py"


def test_special_characters_in_a_path_are_encoded_not_interpreted(monkeypatch):
    seen = serve(monkeypatch)

    run(github_client.get_file_content("octo", "demo", "docs/my file#1?.md"))

    assert seen[0].url.raw_path.decode() == "/repos/octo/demo/contents/docs/my%20file%231%3F.md"
    assert seen[0].url.fragment == ""


def test_dot_directories_and_unicode_names_are_fine(monkeypatch):
    seen = serve(monkeypatch)

    run(github_client.get_file_content("octo", "demo", ".github/workflows/tests.yml"))
    run(github_client.get_file_content("octo", "demo", "ünï/cødé.txt"))

    assert seen[0].url.path == "/repos/octo/demo/contents/.github/workflows/tests.yml"
    assert len(seen) == 2


# ---- input checks ----

@pytest.mark.parametrize(
    "bad_path",
    ["../secret", "a/../b", "..", ".", "a/./b", "a//b", "a\\b", "a\x00b", "a\nb", "x" * 501, None, 5],
)
def test_unsafe_paths_are_rejected_without_calling_github(monkeypatch, bad_path):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="path"):
        run(github_client.get_file_content("octo", "demo", bad_path))


@pytest.mark.parametrize("bad_ref", ["a b", "x..y", "a;b", "a?b", "$(whoami)", "x" * 201, 5, "main\n", "\nmain", "ma\tin"])
def test_unsafe_refs_are_rejected_without_calling_github(monkeypatch, bad_ref):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="ref"):
        run(github_client.get_file_content("octo", "demo", "a.txt", ref=bad_ref))


@pytest.mark.parametrize("good_ref", ["main", "feature/x-1", "v1.2.3", "a1b2c3d4e5f6", "release_1"])
def test_normal_refs_are_accepted(monkeypatch, good_ref):
    seen = serve(monkeypatch)

    run(github_client.get_file_content("octo", "demo", "a.txt", ref=good_ref))

    assert seen[0].url.params["ref"] == good_ref


@pytest.mark.parametrize(
    "owner, repo",
    [("", "demo"), ("octo", ""), ("a b", "demo"), ("octo", "de/mo"), ("../x", "demo"), (None, "demo"), ("octo", None), (5, "demo")],
)
def test_owner_and_repo_must_look_like_names(monkeypatch, owner, repo):
    forbid_network(monkeypatch)

    with pytest.raises(github_client.GitHubError, match="plain names"):
        run(github_client.get_file_content(owner, repo, "a.txt"))


# ---- errors ----

def test_missing_path_in_an_existing_repo_says_the_path_was_not_found(monkeypatch):
    seen = serve(monkeypatch, contents_status=404, repo_status=200)

    with pytest.raises(github_client.GitHubError) as problem:
        run(github_client.get_file_content("octo", "demo", "src/nope.py"))

    assert str(problem.value) == "Path 'src/nope.py' was not found in octo/demo."
    assert [r.url.path for r in seen] == ["/repos/octo/demo/contents/src/nope.py", "/repos/octo/demo"]


def test_missing_path_with_a_ref_mentions_the_ref(monkeypatch):
    serve(monkeypatch, contents_status=404, repo_status=200)

    with pytest.raises(github_client.GitHubError) as problem:
        run(github_client.get_file_content("octo", "demo", "a.txt", ref="dev"))

    message = str(problem.value)
    assert "Path 'a.txt' was not found in octo/demo at 'dev'" in message
    assert "branch, tag or commit" in message


def test_missing_repository_says_the_repository_was_not_found(monkeypatch):
    serve(monkeypatch, contents_status=404, repo_status=404)

    with pytest.raises(github_client.GitHubError) as problem:
        run(github_client.get_file_content("octo", "demo", "a.txt"))

    assert str(problem.value) == "Repository 'octo/demo' was not found."


def test_rate_limit_is_reported(monkeypatch):
    use_fake_github(
        monkeypatch,
        lambda request: httpx.Response(403, headers={"x-ratelimit-remaining": "0"}),
    )

    with pytest.raises(github_client.GitHubError, match="rate limit"):
        run(github_client.get_file_content("octo", "demo", "a.txt"))


def test_rejected_token_gets_a_clear_message_without_leaking_it(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "fake-token-value")
    use_fake_github(monkeypatch, lambda request: httpx.Response(401))

    with pytest.raises(github_client.GitHubError) as problem:
        run(github_client.get_file_content("octo", "demo", "a.txt"))

    assert "token" in str(problem.value)
    assert "fake-token-value" not in str(problem.value)


def test_unexpected_status_is_reported(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(500))

    with pytest.raises(github_client.GitHubError, match="500"):
        run(github_client.get_file_content("octo", "demo", "a.txt"))


def test_network_failure_is_reported(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("no internet")

    use_fake_github(monkeypatch, handler)

    with pytest.raises(github_client.GitHubError, match="Could not reach GitHub"):
        run(github_client.get_file_content("octo", "demo", "a.txt"))


def test_nothing_at_the_top_of_a_repository_hints_at_an_empty_repo(monkeypatch):
    serve(monkeypatch, contents_status=404, repo_status=200)

    with pytest.raises(github_client.GitHubError) as problem:
        run(github_client.get_file_content("octo", "demo"))

    assert str(problem.value) == "Nothing was found at the top of octo/demo (is the repository empty?)."
