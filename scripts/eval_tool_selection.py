"""Measures which tool the local model picks for a plain question.

For each question the model gets the real tools and the real system prompt of
chat.py, and only its FIRST answer is looked at: the tool it chose, or none.
No tool is run and GitHub is not called, only Ollama (must be running).

    python scripts/eval_tool_selection.py            # 3 runs per question
    python scripts/eval_tool_selection.py --runs 5
    python scripts/eval_tool_selection.py --paraphrased   # same tools, other wording
"""

import argparse
import asyncio
import logging
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402
from mcp import Client  # noqa: E402

import chat  # noqa: E402
import server  # noqa: E402

# httpx logs every request at INFO level, that drowns the result lines
logging.getLogger("httpx").setLevel(logging.WARNING)

REPO = "modelcontextprotocol/python-sdk"

# (question, the tool that should be chosen)
CASES = [
    (f"What programming languages does {REPO} use?", "get_repository_languages"),
    (f"How many open issues does {REPO} have?", "get_issue_counts"),
    (f"Are there any open pull requests in {REPO}?", "get_pull_requests"),
    (f"Show the latest 3 commits of {REPO}", "get_commits"),
    (f"Which branches does {REPO} have?", "get_branches"),
    (f"List the open issues of {REPO} that are older than 180 days", "get_old_issues"),
    (f"Show the issues of {REPO} that have the label bug", "get_issues_by_label"),
    (f"Which issues of {REPO} are assigned to octocat?", "get_issues_by_assignee"),
    (f"Which files did pull request 123 of {REPO} change?", "get_pull_request_files"),
    (f"Tell me about {REPO}: stars, license and default branch", "get_repository_details"),
    (f"Show me the README.md of {REPO}", "get_file_content"),
    (f"Search the code of {REPO} for 'def main'", "search_code"),
    ("Find repositories about MCP servers", "search_repositories"),
    (f"What did commit abc1234 change in {REPO}?", "get_commit_details"),
    ("List the repositories of the user modelcontextprotocol", "get_repositories"),
    (f"Show me the details of issue 42 in {REPO}", "get_issue_details"),
]

# the same tools asked in different words, to check the descriptions are not tuned to CASES
PARAPHRASED_CASES = [
    (f"Which languages is {REPO} written in?", "get_repository_languages"),
    (f"What is the number of open and closed issues in {REPO}?", "get_issue_counts"),
    (f"Show me the pull requests of {REPO}", "get_pull_requests"),
    (f"What changed recently in {REPO}? Give me the last 5 commits", "get_commits"),
    (f"What branches exist in {REPO}?", "get_branches"),
    (f"Are there stale issues in {REPO} nobody touched for 200 days?", "get_old_issues"),
    (f"Give me the good first issue issues of {REPO}", "get_issues_by_label"),
    (f"What is octocat working on in {REPO}? Show the issues assigned to them", "get_issues_by_assignee"),
    (f"List the changed files of PR 456 in {REPO}", "get_pull_request_files"),
    (f"How popular is {REPO} and what license does it use?", "get_repository_details"),
    (f"Open the file pyproject.toml of {REPO}", "get_file_content"),
    (f"Where in the code of {REPO} is 'ToolError' used?", "search_code"),
    ("Look for GitHub projects that implement an MCP client", "search_repositories"),
    (f"Explain commit 6152479 of {REPO}", "get_commit_details"),
    ("What repos does the organization anthropics have?", "get_repositories"),
    (f"Read issue number 1000 of {REPO}", "get_issue_details"),
]


async def first_choice(http, tools, question: str) -> str:
    messages = [
        {"role": "system", "content": chat.SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]
    message = await chat.ask_ollama(http, messages, tools)
    calls = message.get("tool_calls") or []
    return calls[0]["function"]["name"] if calls else "(no tool call)"


async def main(runs: int, cases) -> int:
    async with Client(server.mcp) as client, httpx.AsyncClient(timeout=300) as http:
        tools = chat.to_ollama_tools((await client.list_tools()).tools)
        total_right = 0
        for question, expected in cases:
            picks = Counter([await first_choice(http, tools, question) for _ in range(runs)])
            right = picks[expected]
            total_right += right
            others = ", ".join(f"{name} x{n}" for name, n in picks.items() if name != expected)
            print(f"{right}/{runs}  {expected:26} {others}", flush=True)
        total = runs * len(cases)
        print(f"\ncorrect first choice: {total_right}/{total} ({100 * total_right // total}%)")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=3, help="asks per question (default 3)")
    parser.add_argument("--paraphrased", action="store_true", help="use the differently worded questions")
    args = parser.parse_args()
    sys.exit(asyncio.run(main(args.runs, PARAPHRASED_CASES if args.paraphrased else CASES)))
