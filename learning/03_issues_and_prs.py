import os

import httpx
from dotenv import load_dotenv

load_dotenv()
token = os.environ["GITHUB_TOKEN"]

OWNER = "modelcontextprotocol"
REPO = "python-sdk"


def get(path, params=None):
    response = httpx.get(
        f"https://api.github.com{path}",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
        },
        params=params,
    )
    if response.status_code != 200:
        print("request failed:", response.status_code, response.json()["message"])
        raise SystemExit(1)
    return response.json()


# the /issues endpoint returns issues AND pull requests mixed together
items = get(f"/repos/{OWNER}/{REPO}/issues", {"state": "open", "per_page": 30})
prs_in_issues = [item for item in items if "pull_request" in item]
real_issues = [item for item in items if "pull_request" not in item]

print(f"/issues returned {len(items)} items")
print(f"  {len(prs_in_issues)} are pull requests, {len(real_issues)} are real issues")
print()

print("first 5 real issues:")
for issue in real_issues[:5]:
    print(f"  #{issue['number']} {issue['title'][:70]} (by {issue['user']['login']})")
print()

# the /pulls endpoint only returns pull requests
pulls = get(f"/repos/{OWNER}/{REPO}/pulls", {"state": "open", "per_page": 30})
print(f"/pulls returned {len(pulls)} open pull requests")
print("first 5:")
for pr in pulls[:5]:
    print(f"  #{pr['number']} {pr['title'][:70]} ({pr['head']['ref']} -> {pr['base']['ref']})")
