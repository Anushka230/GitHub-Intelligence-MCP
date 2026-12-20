"""Measures which tool the local model picks for a plain question.

For each question the model gets the real tools and the real system prompt of
chat.py, and only its FIRST answer is looked at: the tool it chose, or none.
No tool is run and GitHub is not called, only Ollama (must be running).

    python scripts/eval_tool_selection.py            # 3 runs per question
    python scripts/eval_tool_selection.py --runs 5
    python scripts/eval_tool_selection.py --set paraphrased   # same tools, other wording
    python scripts/eval_tool_selection.py --set fresh         # a third wording
    python scripts/eval_tool_selection.py --set unseen        # a fourth wording
    python scripts/eval_tool_selection.py --set targeted      # issue tools and their neighbours
    python scripts/eval_tool_selection.py --set holdout       # a sixth wording, run once per tuning round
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

# a third wording, written before the descriptions of get_repository_details and
# get_issues_by_assignee were fixed, so it can show whether the fix holds on new questions.
# Those two tools get two questions each, because they were the weak ones.
FRESH_CASES = [
    (f"What tech stack is {REPO} built with?", "get_repository_languages"),
    (f"Tell me how many issues {REPO} has in total", "get_issue_counts"),
    (f"Which pull requests are currently open in {REPO}?", "get_pull_requests"),
    (f"What are the most recent commits in {REPO}?", "get_commits"),
    (f"Show me every branch in {REPO}", "get_branches"),
    (f"Which issues in {REPO} have been open for more than a year?", "get_old_issues"),
    (f"Find issues tagged enhancement in {REPO}", "get_issues_by_label"),
    (f"Which issues is octocat responsible for in {REPO}?", "get_issues_by_assignee"),
    (f"Show the issues in {REPO} that nobody is assigned to", "get_issues_by_assignee"),
    (f"What files does PR 789 in {REPO} touch?", "get_pull_request_files"),
    (f"How many stars and forks does {REPO} have, and what license is it under?", "get_repository_details"),
    (f"Who maintains {REPO} and when was it last updated?", "get_repository_details"),
    (f"Print the LICENSE file of {REPO}", "get_file_content"),
    (f"Find where 'async def' appears in the code of {REPO}", "search_code"),
    ("I'm looking for open source repositories about Kubernetes operators", "search_repositories"),
    (f"Show me what commit 4afe871 did in {REPO}", "get_commit_details"),
    ("Show all public repos belonging to the GitHub user torvalds", "get_repositories"),
    (f"What does issue #77 of {REPO} say?", "get_issue_details"),
]


# a fourth wording, written before the descriptions were changed again and only run once after,
# so it is the fair check. Once a set has been used to tune descriptions, write a new one.
UNSEEN_CASES = [
    (f"Which programming languages are used by {REPO}, in percent?", "get_repository_languages"),
    (f"How many tickets are open versus closed in {REPO}?", "get_issue_counts"),
    (f"Give me a list of PRs for {REPO} that are still open", "get_pull_requests"),
    (f"Who committed to {REPO} lately? Show the last few commits", "get_commits"),
    (f"Is there a develop branch in {REPO}? List the branches", "get_branches"),
    (f"Show me the oldest open issues in {REPO}, anything older than half a year", "get_old_issues"),
    (f"Which issues carry the 'documentation' label in {REPO}?", "get_issues_by_label"),
    (f"What has mona been assigned in {REPO}?", "get_issues_by_assignee"),
    (f"Which files are modified by pull request 321 in {REPO}?", "get_pull_request_files"),
    (f"Give me an overview of the {REPO} repository: license, stars, topics", "get_repository_details"),
    (f"What is in the CONTRIBUTING.md of {REPO}?", "get_file_content"),
    (f"Search {REPO} for usages of 'asyncio.gather'", "search_code"),
    ("Are there any popular GitHub repos for building chat bots in Python?", "search_repositories"),
    (f"Which lines did commit 51def72 add or delete in {REPO}?", "get_commit_details"),
    ("What repositories has the organization microsoft published?", "get_repositories"),
    (f"Summarize issue 2048 of {REPO}", "get_issue_details"),
]


# written before the issue tool descriptions were tuned a second time, aimed at the tools that kept
# being confused (issue details, old issues, assignee, list vs search), plus pull request details.
TARGETED_CASES = [
    (f"Summarize issue 512 of {REPO}", "get_issue_details"),
    (f"What is issue #9 about in {REPO}?", "get_issue_details"),
    (f"Open ticket 33 in {REPO} and tell me who reported it", "get_issue_details"),
    (f"Which issues in {REPO} are more than 90 days old and still open?", "get_old_issues"),
    (f"Show stale issues in {REPO}", "get_old_issues"),
    (f"What are the oldest unresolved issues in {REPO}?", "get_old_issues"),
    (f"Which issues has hubot got assigned in {REPO}?", "get_issues_by_assignee"),
    (f"List unassigned issues in {REPO}", "get_issues_by_assignee"),
    (f"Show the open PRs in {REPO}", "get_pull_requests"),
    (f"Who changed {REPO} recently?", "get_commits"),
    (f"What issues were opened recently in {REPO}?", "list_issues"),
    (f"Show me the newest issues in {REPO}", "list_issues"),
    (f"Search the issues of {REPO} for 'rate limit'", "search_issues"),
    (f"Are there any issues mentioning websocket in {REPO}?", "search_issues"),
    (f"Show issues with the label help wanted in {REPO}", "get_issues_by_label"),
    (f"Count the closed issues in {REPO}", "get_issue_counts"),
    (f"Tell me about pull request 55 in {REPO}", "get_pull_request_details"),
]


# written before the third tuning round and run once after it, the fair check for that round
HOLDOUT_CASES = [
    (f"Are there any issues in {REPO} that have been sitting open since last year?", "get_old_issues"),
    (f"Which open issues in {REPO} are older than three months?", "get_old_issues"),
    (f"Show forgotten issues in {REPO}", "get_old_issues"),
    (f"Show issues nobody has picked up in {REPO}", "get_issues_by_assignee"),
    (f"What is dependabot assigned to in {REPO}?", "get_issues_by_assignee"),
    (f"Give me the latest issues of {REPO}", "list_issues"),
    (f"Find issues about 'timeout' in {REPO}", "search_issues"),
    (f"Read issue 1500 of {REPO}", "get_issue_details"),
    (f"Which issues are labelled bug in {REPO}?", "get_issues_by_label"),
    (f"What is the total number of issues in {REPO}?", "get_issue_counts"),
    (f"What were the latest changes pushed to {REPO}?", "get_commits"),
    (f"Which PRs are waiting for review in {REPO}?", "get_pull_requests"),
]


# written before the system prompt of chat.py was changed, to compare the prompt before and after
CONFIRM_CASES = [
    (f"Show me issues in {REPO} that were opened more than 2 years ago", "get_old_issues"),
    (f"Any ancient open issues in {REPO}?", "get_old_issues"),
    (f"Which tickets in {REPO} are over 6 months old?", "get_old_issues"),
    (f"Which issues are still waiting for an owner in {REPO}?", "get_issues_by_assignee"),
    (f"Which issues does torvalds own in {REPO}?", "get_issues_by_assignee"),
    (f"What is the maintainer alice working on in {REPO}?", "get_issues_by_assignee"),
    (f"What are the newest issues in {REPO}?", "list_issues"),
    (f"Look for issues in {REPO} that talk about memory leaks", "search_issues"),
    (f"Show me the issues in {REPO} marked as question", "get_issues_by_label"),
    (f"What is the status of issue 4000 in {REPO}?", "get_issue_details"),
    (f"How many closed issues does {REPO} have?", "get_issue_counts"),
    (f"What happened in {REPO} this week? Show commits", "get_commits"),
    (f"Show me the release branches of {REPO}", "get_branches"),
    (f"Is {REPO} mostly Python or something else?", "get_repository_languages"),
]


QUESTION_SETS = {"original": CASES, "paraphrased": PARAPHRASED_CASES, "fresh": FRESH_CASES, "unseen": UNSEEN_CASES, "targeted": TARGETED_CASES, "holdout": HOLDOUT_CASES, "confirm": CONFIRM_CASES}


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
    parser.add_argument(
        "--set", choices=sorted(QUESTION_SETS), default="original",
        help="which questions to ask: the original ones, the same tools reworded, or a third or fourth wording",
    )
    args = parser.parse_args()
    sys.exit(asyncio.run(main(args.runs, QUESTION_SETS[args.set])))
