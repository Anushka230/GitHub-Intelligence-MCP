import os

import httpx
from dotenv import load_dotenv

load_dotenv()
token = os.environ["GITHUB_TOKEN"]

response = httpx.get(
    "https://api.github.com/user/repos",
    headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    },
    params={"per_page": 100, "sort": "updated", "affiliation": "owner"},
)

if response.status_code != 200:
    print("request failed:", response.status_code, response.json()["message"])
    raise SystemExit(1)

repos = response.json()
print("repos returned:", len(repos))
print("requests left this hour:", response.headers["x-ratelimit-remaining"])
print()

for repo in repos:
    visibility = "private" if repo["private"] else "public"
    language = repo["language"] or "-"
    print(f"{repo['name']:<35} {visibility:<8} {language:<12} stars={repo['stargazers_count']}")
