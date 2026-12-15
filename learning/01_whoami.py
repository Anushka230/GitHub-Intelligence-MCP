import os

import httpx
from dotenv import load_dotenv

load_dotenv()
token = os.environ["GITHUB_TOKEN"]

response = httpx.get(
    "https://api.github.com/user",
    headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    },
)

print("status:", response.status_code)
data = response.json()
print("login:", data["login"])
print("public repos:", data["public_repos"])
