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


commits = get(f"/repos/{OWNER}/{REPO}/commits", {"per_page": 5})
print(f"last {len(commits)} commits:")
for item in commits:
    sha = item["sha"][:7]
    git_info = item["commit"]
    message = git_info["message"].split("\n")[0]
    author_name = git_info["author"]["name"]
    date = git_info["author"]["date"][:10]
    # item["author"] is the GitHub account, it is None if the email isn't linked to one
    account = (item["author"] or {}).get("login", "no GitHub account")
    print(f"  {sha} {date} {message[:60]}")
    print(f"          name in commit: {author_name} | GitHub account: {account}")
print()

branches = get(f"/repos/{OWNER}/{REPO}/branches", {"per_page": 100})
print(f"branches returned: {len(branches)}")
for branch in branches[:8]:
    print(f"  {branch['name']} (protected: {branch['protected']})")
