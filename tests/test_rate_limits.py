# how GitHub's limits are reported: primary rate limit, secondary rate limit, plain refusal

from datetime import datetime, timezone

import httpx
import pytest

import github_client
from fake_github import run, use_fake_github

NOW = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)
SECRET = "ghp_THIS_IS_A_FAKE_TOKEN_FOR_TESTS_123456"


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(github_client, "_now", lambda: NOW)
    monkeypatch.setenv("GITHUB_TOKEN", SECRET)


def answer(monkeypatch, status, headers=None, body=None):
    use_fake_github(monkeypatch, lambda request: httpx.Response(status, headers=headers or {}, json=body or {}))


def message_for(monkeypatch, status, headers=None, body=None):
    answer(monkeypatch, status, headers, body)
    with pytest.raises(github_client.GitHubError) as info:
        run(github_client.get_repository_details("octo", "demo"))
    return str(info.value)


# ---- primary rate limit ----

def test_primary_limit_says_when_it_resets(monkeypatch):
    reset = int(NOW.timestamp()) + 12 * 60
    text = message_for(monkeypatch, 403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(reset)})

    assert "rate limit" in text
    assert "about 12 minutes" in text


def test_primary_limit_rounds_up_to_the_next_minute(monkeypatch):
    reset = int(NOW.timestamp()) + 12 * 60 + 30
    text = message_for(monkeypatch, 403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(reset)})

    assert "about 13 minutes" in text


def test_a_json_body_that_is_not_an_object_does_not_break_the_message(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(403, json=["not", "an", "object"],
                                                                  headers={"x-ratelimit-remaining": "9"}))

    with pytest.raises(github_client.GitHubError, match="refused"):
        run(github_client.get_repository_details("octo", "demo"))


def test_primary_limit_reset_in_less_than_a_minute_says_one_minute(monkeypatch):
    reset = int(NOW.timestamp()) + 20
    text = message_for(monkeypatch, 403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(reset)})

    assert "about 1 minute" in text and "minutes" not in text


@pytest.mark.parametrize("reset", ["", "soon", "-5", "0"])
def test_primary_limit_with_a_useless_reset_header_still_reports_the_limit(monkeypatch, reset):
    text = message_for(monkeypatch, 403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": reset})

    assert "rate limit" in text
    assert "resets in" not in text


def test_primary_limit_without_a_token_suggests_setting_one(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    assert "GITHUB_TOKEN" in message_for(monkeypatch, 403, {"x-ratelimit-remaining": "0"})


def test_primary_limit_with_a_token_does_not_suggest_one(monkeypatch):
    assert "GITHUB_TOKEN" not in message_for(monkeypatch, 403, {"x-ratelimit-remaining": "0"})


# ---- secondary rate limit ----

def test_403_with_retry_after_is_a_secondary_limit_and_says_how_long(monkeypatch):
    text = message_for(monkeypatch, 403, {"retry-after": "45", "x-ratelimit-remaining": "4000"})

    assert "secondary rate limit" in text
    assert "45 seconds" in text


def test_403_with_the_secondary_limit_text_in_the_body(monkeypatch):
    body = {"message": "You have exceeded a secondary rate limit. Please wait a few minutes."}

    text = message_for(monkeypatch, 403, {"x-ratelimit-remaining": "4000"}, body)

    assert "secondary rate limit" in text


def test_the_old_abuse_wording_in_the_body_is_also_recognised(monkeypatch):
    body = {"message": "You have triggered an abuse detection mechanism."}

    assert "secondary rate limit" in message_for(monkeypatch, 403, {"x-ratelimit-remaining": "4000"}, body)


def test_429_with_retry_after_says_how_long(monkeypatch):
    text = message_for(monkeypatch, 429, {"retry-after": "20"})

    assert "rate limit" in text
    assert "20 seconds" in text


@pytest.mark.parametrize("value", ["abc", "", "0", "-3", "1.5"])
def test_a_useless_retry_after_header_is_ignored(monkeypatch, value):
    body = {"message": "You have exceeded a secondary rate limit."}

    text = message_for(monkeypatch, 403, {"retry-after": value, "x-ratelimit-remaining": "4000"}, body)

    assert "secondary rate limit" in text
    assert "seconds" not in text and "second." not in text


@pytest.mark.parametrize("value", ["abc", "", "0", "-3", "1.5"])
def test_a_useless_retry_after_header_alone_is_a_plain_refusal(monkeypatch, value):
    text = message_for(monkeypatch, 403, {"retry-after": value, "x-ratelimit-remaining": "4000"})

    assert "refused" in text


def test_retry_after_of_one_second_is_singular(monkeypatch):
    assert "1 second." in message_for(monkeypatch, 429, {"retry-after": "1"})


# ---- plain refusal ----

def test_plain_403_is_a_refusal_with_a_permission_hint(monkeypatch):
    text = message_for(monkeypatch, 403, {"x-ratelimit-remaining": "4000"}, {"message": "Resource not accessible"})

    assert "refused" in text
    assert "permission" in text
    assert "rate limit" not in text


def test_a_body_that_is_not_json_does_not_break_the_message(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(403, content=b"<html>nope</html>",
                                                                  headers={"x-ratelimit-remaining": "9"}))

    with pytest.raises(github_client.GitHubError, match="refused"):
        run(github_client.get_repository_details("octo", "demo"))


@pytest.mark.parametrize("status, headers", [
    (403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "9999999999"}),
    (403, {"retry-after": "30"}),
    (429, {"retry-after": "30"}),
    (403, {}),
])
def test_no_limit_message_contains_the_token(monkeypatch, status, headers):
    assert SECRET not in message_for(monkeypatch, status, headers, {"message": f"bad {SECRET}"})
