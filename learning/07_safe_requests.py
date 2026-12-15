import os
import time

import httpx
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.environ["GITHUB_TOKEN"]
API = "https://api.github.com"
LOW_REQUESTS_WARNING = 10


class GitHubAPIError(Exception):
    pass


def reset_time(response):
    # x-ratelimit-reset is a unix timestamp (seconds since 1970)
    reset = response.headers.get("x-ratelimit-reset")
    if reset is None:
        return "later"
    return time.strftime("%H:%M:%S", time.localtime(int(reset)))


def check_response(response):
    code = response.status_code
    if code == 200:
        remaining = response.headers.get("x-ratelimit-remaining")
        if remaining is not None and int(remaining) < LOW_REQUESTS_WARNING:
            print(f"  warning: only {remaining} requests left, resets at {reset_time(response)}")
        return
    if code == 401:
        raise GitHubAPIError("401: the token is wrong, expired or revoked")
    if code in (403, 429):
        if response.headers.get("x-ratelimit-remaining") == "0" or code == 429:
            raise GitHubAPIError(f"rate limit reached, try again after {reset_time(response)}")
        raise GitHubAPIError("403: the token isn't allowed to do this")
    if code == 404:
        raise GitHubAPIError("404: not found (or it is private and the token can't see it)")
    if code == 422:
        raise GitHubAPIError("422: GitHub didn't accept the request, check the parameters")
    if code >= 500:
        raise GitHubAPIError(f"{code}: GitHub is having problems, try again later")
    raise GitHubAPIError(f"unexpected status {code}")


def get_json(path, params=None, token=TOKEN, base=API):
    try:
        response = httpx.get(
            f"{base}{path}",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
            },
            params=params,
            timeout=15,
        )
    except httpx.HTTPError as exc:
        raise GitHubAPIError(f"could not reach GitHub ({exc.__class__.__name__})") from exc
    check_response(response)
    return response.json()


def try_it(label, **kwargs):
    print(f"{label}:")
    try:
        data = get_json(**kwargs)
        print("  ok, got:", data["full_name"])
    except GitHubAPIError as exc:
        print("  error:", exc)


try_it("working request", path="/repos/octocat/Hello-World")
try_it("repo that doesn't exist", path="/repos/octocat/no-such-repo-xyz")
try_it("fake token", path="/user", token="github_pat_fake")
try_it("no connection", path="/repos/octocat/Hello-World", base="http://localhost:9")

# a rate-limit reply can't be triggered safely, so build a fake one
print("simulated rate limit:")
fake = httpx.Response(
    403,
    headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(int(time.time()) + 600)},
)
try:
    check_response(fake)
except GitHubAPIError as exc:
    print("  error:", exc)
