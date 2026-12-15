import os

import httpx
from dotenv import load_dotenv

load_dotenv()
token = os.environ["GITHUB_TOKEN"]

query = "repo:modelcontextprotocol/python-sdk is:issue is:open timeout"

response = httpx.get(
    "https://api.github.com/search/issues",
    headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    },
    params={"q": query, "per_page": 5, "sort": "created", "order": "desc"},
)

if response.status_code != 200:
    print("request failed:", response.status_code, response.json()["message"])
    raise SystemExit(1)

data = response.json()
print("query:", query)
print("total matches:", data["total_count"])
print("returned in this page:", len(data["items"]))
print("search requests left this minute:", response.headers["x-ratelimit-remaining"])
print()

for issue in data["items"]:
    print(f"#{issue['number']} {issue['created_at'][:10]} {issue['title'][:70]}")
    print(f"    comments: {issue['comments']} | url: {issue['html_url']}")
