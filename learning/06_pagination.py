import os

import httpx
from dotenv import load_dotenv

load_dotenv()
token = os.environ["GITHUB_TOKEN"]

OWNER = "modelcontextprotocol"
REPO = "python-sdk"
PER_PAGE = 100
MAX_PAGES = 20  # safety stop, so a mistake can't loop forever

headers = {
    "Authorization": f"Bearer {token}",
    "Accept": "application/vnd.github+json",
}

all_branches = []
page = 1

while page <= MAX_PAGES:
    response = httpx.get(
        f"https://api.github.com/repos/{OWNER}/{REPO}/branches",
        headers=headers,
        params={"per_page": PER_PAGE, "page": page},
    )
    if response.status_code != 200:
        print("request failed:", response.status_code, response.json()["message"])
        raise SystemExit(1)

    items = response.json()
    print(f"page {page}: got {len(items)} branches")

    if page == 1:
        print("  Link header:", response.headers.get("link"))

    all_branches.extend(items)

    # a page with fewer items than PER_PAGE is the last one
    if len(items) < PER_PAGE:
        break
    page += 1

print()
print("total branches:", len(all_branches))
print("requests left this hour:", response.headers["x-ratelimit-remaining"])
