# Project learning notes

Log of what I did each session, what I learned, and what's next.

## How it fits together

```
me (chat) -> local AI model (Ollama) -> MCP server (Python) -> GitHub API
```

- **GitHub API**: GitHub's public data (repos, issues, commits) as JSON.
- **MCP server**: a Python program that gives an AI model a list of tools it can call, like `get_repo_summary`.
- **Ollama**: runs open-source models on my own laptop, free and offline.
- **Git/GitHub**: history on my machine, backup online.

## My setup

- Windows 11, i3 12th gen, 12 GB RAM. C: is almost full, so everything big lives on E:.
- Project: `E:\Dev\GitHub-Intelligence-MCP`
- Python 3.10.1 in `.venv`, Git 2.41, VS Code, Ollama 0.40
- Model: `llama3.2:3b` (2 GB, about 12 tokens/s on CPU)
- Models are stored in `E:\Dev\ollama-models`, outside the repo so they never get committed.

## Session 1: setup

- Found my external drive (E:) and made the repo with a `.gitignore`. First commit and push to GitHub.
- Installed Ollama and downloaded `llama3.2:3b`.

Learned:
- A commit is a saved snapshot, a push uploads commits to GitHub. `origin` is the name for the GitHub address.
- `.gitignore` lists files Git should skip (`.venv/`, `__pycache__/`).
- A virtual environment is a private copy of Python and packages for one project.
- An environment variable is a Windows setting programs can read. Ollama reads `OLLAMA_MODELS` to know where to keep models.

Problem: C: only had 6.6 GB free and Ollama saves models on C: by default. I set `OLLAMA_MODELS` to a folder on E:, but the model still downloaded to C: because the Ollama service had started before the variable existed. I stopped Ollama, moved the files with `robocopy /E /MOVE`, restarted it, and checked with `ollama list`. (Robocopy exit code 1 means "copied fine".)

Also: my first commit message was `"..."`. Not helpful. Writing proper messages now.

Commands: `git log --oneline`, `git remote -v`, `ollama pull llama3.2:3b`, `ollama list`, `ollama run llama3.2:3b "..."`

## Session 2: dependencies

- Upgraded pip inside `.venv` and installed `mcp` and `httpx`.
- Added `requirements.txt`.

Learned:
- Activating the venv only lasts for one terminal window.
- `python -m pip` always uses the pip that belongs to that Python. Plain `pip` showed the one on C:.
- `requirements.txt` lists the packages so `pip install -r requirements.txt` rebuilds the setup.

Problem: pip kept warning about `~ip-21.2.4.dist-info`. It was left over from an interrupted upgrade, so I deleted the two `~ip` folders in `.venv`.

## Session 3: first MCP server

- Wrote `server.py` with a `hello` tool and tested it with the SDK's client.

Learned:
- A tool is just a Python function. The AI reads its name, type hints and docstring to decide when to use it.
- The server talks over stdio: the AI app starts it and sends messages through stdin/stdout. That's why running it by hand looks frozen, it's waiting for a client.
- In mcp 2.x `FastMCP` was renamed to `MCPServer`. Most tutorials still use the old name, so I checked the installed package instead.

## Session 4: get_repo_summary

- Added `github_client.py` (calls the GitHub API with `httpx`) and the `get_repo_summary` tool.
- Handles 404, rate limits (403/429), network errors and odd status codes.

Learned:
- `async`/`await` lets the program wait on the network without freezing.
- Unauthenticated GitHub requests are limited to 60 per hour. A `GITHUB_TOKEN` env var raises it to 5000.
- In MCP, only `ToolError` shows its message to the AI. Any other exception just becomes "Error executing tool ...". I used `ValueError` first and the error text was lost.

## Session 5: tests

- Added `pytest`, `requirements-dev.txt`, `pytest.ini` and 11 tests for `github_client.py`.
- Tests use `httpx.MockTransport` as a fake GitHub, so no internet is needed.
- Checked the tests can fail: broke the 404 check on purpose, one test failed, then restored the file with `git checkout`.

Learned: a mock replaces something slow or unreliable, `monkeypatch` swaps it out for one test only, and a test that can't fail proves nothing.

## Session 6: list_open_issues

- Moved the shared error handling into `_get_json` so both tools use it. The old tests still passed, so nothing broke.
- Added `list_open_issues` with 14 more tests (25 total).
- Tried it live over MCP on a real repo.

Learned:
- GitHub's issues endpoint also returns pull requests (they have a `pull_request` key), so I filter them out. I fetch 100 first and then apply the limit, otherwise PRs can crowd out real issues.
- Refactoring means reorganizing code without changing what it does. The tests are the safety net.
- `@pytest.mark.parametrize` runs one test with several inputs.
- My test script crashed printing an emoji from an issue title (Windows console encoding). Not a server bug. `python -X utf8` fixes it.

## Session 7: chat.py (Ollama + the tools)

- Wrote `chat.py`. It starts `server.py`, gets the tool list, sends my question and the tools to Ollama (`/api/chat` through `httpx`), runs whatever tool the model asks for, and gives the result back until the model answers in plain text.
- Run it with `python chat.py "question"` for one answer, or without arguments for a chat.
- Tried three questions: stars/language of a repo, 3 open issues, and a repo that doesn't exist. `llama3.2:3b` picked the right tool every time and used the real data. For the missing repo it passed on our "not found" error instead of making up a license.

Learned:
- Ollama needs the tool info in its own format (`type: function` plus name, description, parameters), but the content comes straight from the MCP server's tool list.
- Tool calling is a loop: model asks for a tool, I run it, send the result back, model asks again or answers. I capped it at 5 rounds so it can't loop forever.
- The 3B model adds made-up arguments (`stars=None`, `forks=None`) to tool calls. I filter the arguments against each tool's schema (`clean_args`) before calling.
- The model sometimes adds its own formatting to answers. Fine for now.

Commands: `python chat.py "..."`, `python -X utf8 chat.py` if the console chokes on emoji.

## Session 8: learning the GitHub REST API (no MCP)

Went back to basics and wrote seven small scripts in `learning/` that call GitHub directly with `httpx`.

- Made a fine-grained personal access token with read-only Contents, Issues, Pull requests (Metadata is added automatically), 30 day expiry.
- Saved it in `.env` as `GITHUB_TOKEN`. `.gitignore` already ignores `.env`. `.env.example` is the safe template that gets committed.
- Installed `python-dotenv` (added to `requirements.txt`) so `load_dotenv()` can read `.env`.
- `01_whoami.py`: `GET /user`, proves the token works.
- `02_my_repos.py`: `GET /user/repos`, my 14 repos (13 public, 1 private).
- `03_issues_and_prs.py`: `/issues` vs `/pulls` on modelcontextprotocol/python-sdk.
- `04_commits_and_branches.py`: commits and branches.
- `05_search_issues.py`: `GET /search/issues` with GitHub's query syntax.
- `06_pagination.py`: looping through pages to get all 164 branches.
- `07_safe_requests.py`: one `get_json()` that turns 401, 403, 404, 422, 5xx and network failures into clear errors.

Learned:
- API = a way for one program to ask another for data. REST = doing that with URLs and HTTP. I only use GET, so nothing on GitHub can change.
- Status codes: 2xx ok, 4xx my mistake (401 bad token, 403 not allowed or rate limited, 404 not found), 5xx GitHub's problem.
- A token in the `Authorization: Bearer ...` header raises the rate limit from 60 to 5000 requests an hour. Search has its own limit of 30 a minute.
- 404 can also mean a private repo I can't see. A 403 can be a rate limit or missing permission, `x-ratelimit-remaining` tells which.
- `/issues` also returns pull requests (they have a `pull_request` key).
- A commit has two authors: the name typed into git config (`commit.author.name`) and the real GitHub account (`author.login`), which can be `None`.
- Lists stop at one page (30 by default, 100 max). I kept asking for `page=1, 2, ...` until a page came back short. The first script only saw 100 of 164 branches.
- Never paste the token anywhere except `.env`, and check what Git sees with `git status` before committing.

Noticed: `list_open_issues` in `github_client.py` only fetches one page (100 items), so on a busy repo it can miss issues. Also it doesn't load `.env` yet.

## Session 9: using the lessons in the real project

- `github_client.py` now loads `.env` itself with `load_dotenv(Path(__file__).parent / ".env")`, so the token is found even if the server is started from another folder. A variable already set in Windows still wins over `.env`.
- Made `list_open_issues` follow pages (test-first). It asks for `page=1, 2, ...` and stops when it has enough real issues, when a page comes back short, or after `MAX_PAGES = 5`.
- Wrote 7 tests first and ran them to see them fail (6 failed, 1 passed by accident), then changed the code until all 32 passed.
- Checked live: 30 issues from python-sdk, no duplicates.

Learned:
- Test-first: the failing tests describe what the code should do, and watching them fail proves they test something. The one that passed straight away is still useful as a guard against fetching too many pages.
- The fake server in the tests records which pages were asked for, so I can check the number of requests and not just the result.
- The page cap exists so one question can never burn through the rate limit.
- The token is read-only but it can see my private repos, so anything the tools return about them could leak if I share an answer.

Commands: `python -m pytest -q`

## Session 10: README

- Wrote `README.md`: what the project is, the tools, setup, how to run `chat.py` and the tests, what's in the repo, and the limits.
- Checked that every file and command it mentions exists, and that `requirements-dev.txt` resolves.

Learned:
- A README is what people see first on the repo page, so it should say what it does, how to run it, and what doesn't work well.
- Keep the setup steps short and honest. I haven't tried them from a fresh clone yet.
- Mark the token as optional and say what it changes (60 vs 5000 requests an hour).

## Session 11: MCP from the basics (`mcp_learning/`)

Built a tiny MCP server and clients in `mcp_learning/`, with no GitHub in them, to understand how the two sides talk.

- `01_calculator_server.py`: server with two tools, `add(a, b)` and `current_time()`.
- `02_client.py`: starts the server, does the handshake and lists the tools.
- `03_call_tools.py`: calls the tools and reads the results, including wrong calls (wrong type, missing argument, unknown tool).
- `04_raw_messages.py`: no MCP library, just a subprocess and JSON lines on stdin/stdout, so I can see the real messages.

Learned:
- MCP is a standard way for an AI app (host, with a client inside) to use a server's tools, resources and prompts. One server works with any client. REST needs separate code for every API, MCP lets the client ask `tools/list` and get a machine-readable menu.
- "FastMCP" is called `MCPServer` in mcp 2.x (`from mcp.server.mcpserver import MCPServer`). I did not install the separate `fastmcp` package, one SDK is enough.
- A tool is a function. Its name comes from the function name, the description from the docstring, the arguments from the type hints. `a: float` means `add(2, 3)` gives `5.0`.
- stdio: the client starts the server as a child process, one JSON message per line. The server must never `print()` to stdout, logs go to stderr. Closing stdin stops the server.
- Flow: `initialize` -> `notifications/initialized` -> `tools/list` -> `tools/call`. Messages are JSON-RPC 2.0: a request has an `id` and gets a reply with the same `id`, a notification has no `id` and no reply.
- A tool that fails still returns a normal result with `isError: true` and a message the model can read. A real JSON-RPC `error` is for protocol problems.
- Streamable HTTP is the other transport (one URL, POST requests, for remote servers). I've only read about it so far.

Commands: `python mcp_learning\01_calculator_server.py` (looks frozen, it waits for a client, Ctrl+C), `python mcp_learning\02_client.py`

## Session 12: Streamable HTTP

Ran the same calculator server over HTTP instead of stdio.

- `05_http_server.py`: imports the calculator from `01` and runs `mcp.run(transport="streamable-http", host="127.0.0.1", port=8000)`. The server waits at `http://127.0.0.1:8000/mcp`.
- `05_http_client.py`: `Client("http://127.0.0.1:8000/mcp")`, lists the tools and calls `add` and `current_time`. If nothing is listening it prints a message instead of a traceback.

Learned:
- Only the transport changes. The tools and the messages are the same, a URL string replaces `StdioServerParameters` in the client.
- With stdio the client starts the server and it dies with the client. With HTTP I start the server myself, it keeps running and many clients can connect.
- Every MCP message is a `POST` to the one `/mcp` address. The server log showed `POST /mcp ... 200 OK`, so an HTTP MCP server is just a web server and the status codes from Phase 2 apply.
- Uvicorn is the web server underneath (it came with `mcp`).
- `host="127.0.0.1"` means only my computer can connect. `0.0.0.0` would open it to the whole network, and this server has no login.
- `import 01_calculator_server` is not valid Python because the name starts with a digit, `importlib.import_module("01_calculator_server")` takes the name as a string.
- The SDK uses its own HTTP library (`httpx2`), so catching `httpx.ConnectError` did not work. I check the port with a plain socket first instead.

Commands: `python mcp_learning\05_http_server.py` in one terminal, `python mcp_learning\05_http_client.py` in another, Ctrl+C to stop the server.

## README check (done between sessions 11 and 12)

Tried the README setup from scratch in a temporary folder: fresh `git clone`, new `.venv`, `pip install -r requirements.txt` and `requirements-dev.txt`, `pytest` (32 passed), then `chat.py` with no `.env` and no token. All worked, so the token really is optional. Not covered: the `ollama pull` download (model was already there) and `activate` (I called the venv's python directly). A new venv shows a harmless "pip 21.2.4, newer version available" warning, I may add a line about it to the README, plus the PowerShell execution policy tip for `activate`.

Also fixed my commit identity: the repo's git email is now my GitHub noreply address, so commits count for my account. The old commits were re-authored and force-pushed.

## Session 13: list_recent_commits

First new GitHub tool after the learning phases, written test-first.

- Wrote 15 tests first (`tests/test_list_recent_commits.py`) and ran them: all 15 failed because the function didn't exist.
- Added `list_recent_commits(owner, repo, limit=10)` to `github_client.py` and as a tool in `server.py`. Limit is 1 to 30.
- Each commit gives: short hash (7 characters), first line of the message, author name, GitHub login (can be `None`), date, url.
- Added a 409 case to `_get_json`: GitHub answers 409 for a repo with no commits, the message now says the repo is empty.
- 47 tests pass. Tried it live over MCP and through `chat.py`: the model picked the new tool by itself and listed my last 3 commits correctly.

Learned:
- Writing the tests first made me decide the behavior before the code: what fields, what limit, what happens for an empty repo or a commit with no linked account.
- The commit's author name (from `git config user.name`) and the GitHub login (the account the email belongs to) are different things. The model said "Abhay Stark" because I only gave it the name first. I can change the name with `git config user.name`.
- The live result also proved the email fix: all my newest commits show up under my own account.
- A new tool is three small pieces: the function in `github_client.py`, the wrapper in `server.py` that turns `GitHubError` into `ToolError`, and the tests.
- The three test files repeat the same helper functions. Worth moving into one shared file later.

Commands: `python -m pytest -q`

## Session 14: list_branches

Second new tool, test-first again.

- Wrote 20 tests first (`tests/test_list_branches.py`), all failed. Then added `list_branches(owner, repo, limit=30, search=None)` to `github_client.py` and as a tool in `server.py`. 67 tests pass.
- Each branch gives name, protected, and the short hash of its latest commit. `limit` is 1 to 100.
- Plain listing only needs page 1, so I added an optional `search` (part of the name, not case sensitive). That makes pages matter, a match can be on any page.
- It follows pages until it has `limit` matches, a page comes back short, or `MAX_PAGES` (5) is hit, same loop as `list_open_issues`.
- Tried it live on python-sdk (164 branches): `startup-cost` only exists on page 2 and was found. The run made 6 requests, which matched the pages I expected (1 + 2 + 2 + 1).
- Through `chat.py` the model called `list_branches` with `search='startup-cost'` by itself and answered correctly.

Learned:
- An empty search string is inside every name (`"" in "main"` is `True`), so "no search" needs no special case.
- `limit` is capped at 100 so a small model doesn't get hundreds of entries at once.
- Counting the requests a test run made is a good way to check that the paging works the way I think it does.
- If nothing matches in the first 500 branches the tool returns an empty list, which looks the same as "no such branch". Fine for now, the cap protects the rate limit.

Commands: `python -m pytest -q`

## Session 15: search_issues

Third new tool, test-first. This one needed the most care because the model supplies free text that goes into GitHub's search query.

- Wrote 31 tests first, all failed. Then added `search_issues(owner, repo, query, state="open", limit=10)` to `github_client.py` and as a tool in `server.py`. 98 tests pass.
- The code builds the query itself: `repo:owner/repo is:issue state:open <text>`. `state` is open, closed or all, `limit` is 1 to 30.
- Result is `{"total_count": N, "issues": [...]}` so the model knows how many matches there are in total, not only how many it was given.
- Safety: GitHub combines several `repo:` filters, so text like `repo:someone/else` would search other repos. The search text can't contain `repo:`, `org:`, `user:`, `is:`, `type:` or `state:` filters (checked with a regular expression), and `owner`/`repo` must be plain names. `label:bug` and similar still work.
- Checked the tests can fail: switched the filter check off, exactly the 6 scope tests failed.
- Added a 422 message to `_get_json`: GitHub answers 422 when the repo doesn't exist or the search text is bad.
- Live on python-sdk: 25 open and 198 closed issues mention "timeout". `repo:torvalds/linux bug` and `is:pr bug` were blocked before any request was made.

Learned:
- Anything a model types into a query is untrusted input. Validate it before it reaches the API, and write tests for the attacks, not only for the normal case.
- Search has its own rate limit (30 a minute) and wraps its results in `items` with a `total_count`.
- Results come back best match first, not by date. The model said "newest two" but just took the first two, so the claim was wrong. I should add a `sort` option.
- A tool that returns a plain `dict` has no `structured_content`, only JSON text. `chat.py` reads the text so it doesn't matter, but my test script assumed otherwise and crashed.
- The model sent `limit` as the text `'30'`. The SDK converted it, but small models are sloppy, which is one more reason to validate.

Commands: `python -m pytest -q`

## Session 16: sort option for search_issues

Test-first again.

- Wrote 11 tests first: 10 failed, 1 passed straight away (default sends no sort parameters, a guard). Then added `sort` to `search_issues`: `best_match` (default), `newest`, `updated`. 109 tests pass.
- A small table, `SEARCH_SORTS`, maps each name to the parameters GitHub needs: `best_match` adds nothing, `newest` adds `sort=created&order=desc`, `updated` adds `sort=updated&order=desc`. The code just does `params.update(SEARCH_SORTS[sort])`.
- `sort` is lowercased and stripped first, so `" Newest "` works. An unknown value gives a clear error. It is never put in the search text, so it can't change the search scope.
- Checked live on python-sdk against the real dates: `newest` is strictly descending by created date, `updated` by last activity, and the default is still best match.

Learned:
- A lookup table (dict) is easier to read and to extend than a chain of `if`s.
- Check a "newest" feature against the real dates, not just against the parameters it sends.
- The 3B model did not use `sort` even though the tool description says to. I asked the same question as before ("newest two") and it called `search_issues` without `sort`, then still said "the newest two" while printing a 2025 creation date next to it. The tool is right, the model is not reliable at picking optional arguments. A sentence in the system prompt of `chat.py` may help more than the tool description, I want to try that.

Commands: `python -m pytest -q`

## Session 17: steering the small model with the system prompt

The 3B model ignored the `sort` hint in the tool description, so I tried the system prompt in `chat.py`.

- Added one sentence: when the user asks for the newest or latest issues, call `search_issues` with `sort` set to `newest`.
- Same question as before ("newest two" timeout issues in python-sdk), run 3 times: all 3 called `search_issues` with `sort: 'newest'` and gave #3891 and #3851, which are correct. Before the change it failed 2 out of 2.
- Regression check with other questions: stars still uses `get_repo_summary`, commits uses `list_recent_commits`, an authentication search uses `search_issues` without `sort`. All 109 tests still pass (`chat.py` has no tests of its own).
- On one commits question I saw `fed2e3e` listed first, but the newest commit is `9d9dee2`. I had only printed two lines of that answer so I could not tell if the model reordered them. The tool returned the right order and a rerun was correct.

Learned:
- A small model pays more attention to the system prompt than to the tool descriptions.
- The model's answers change from run to run, so one good run proves little. Run it a few times and check the tool's real output when something looks off.
- This fix is narrow: one sentence per quirk, only tested with one phrasing, and a long prompt can confuse a small model. The tools still validate their inputs, so a sloppy call can't do harm.
- Print the whole answer when checking, not just the first lines.

Commands: `python chat.py "question"`

## Session 18: list_my_repos (public only by default)

Last tool from my Phase 2 list. My token can see my private repo, so I decided the rules before writing code.

- Public repos only by default. Private ones only with an explicit `include_private=True`, and the tool description tells the model never to set it unless I clearly ask.
- Wrote 26 tests first, all failed. Then added `list_my_repos(limit=30, include_private=False)` to `github_client.py` and as a tool in `server.py`.
- It asks GitHub for `visibility=public` by default (`all` only with a real `True`), and also drops private repos on my side before returning, in case GitHub ever sends one. It follows pages if the filter leaves too few repos.
- A missing or blank `GITHUB_TOKEN` fails straight away without calling GitHub. A 401 gets a clear message that never contains the token.
- Checked the protections can fail: broke each one in turn (the drop-private safeguard, `is True`, the `visibility` default, the token check) and tests failed every time.
- Live: default gave 13 repos, 0 private. `include_private=True` gave 14, 1 private. Through `chat.py` the model listed my 5 latest repos and the private repo's name appeared nowhere.

Found a real hole while testing live: `include_private='yes'` (text) returned my private repo. The MCP layer converts argument types before my function runs, so `"yes"` had already become `True`. My `is True` check could not see it. Fix: `include_private: StrictBool = False` in `server.py` (from pydantic), which only accepts a real JSON `true` or `false`. Now `"yes"`, `"true"`, `"1"`, `"on"` and `1` are all refused before any request to GitHub.

Learned:
- Type conversion in the framework can undo a check inside my own function. Test through the real MCP layer, not only the helper function.
- A tool that returns a list comes back as one text block per item. My first privacy tests only read the first block, so "no private repo in the result" passed without looking at the second repo. Always read every block, and make a test fail first before trusting it.
- Privacy needs two layers: ask GitHub for the right thing, and also filter what comes back.
- Even with all this, the token itself can still see my private repo. A token limited to public repos would be stronger, but I would lose `include_private`.

Tests: 144 pass (`python -m pytest -q`).

## Session 19: README update

The README still described three tools and the server has seven, so I rewrote the parts that were out of date.

- Tools table now lists all 7 tools with their real arguments and limits.
- Added a short note on the two safeguards: `search_issues` can't be pointed at another repo, and `list_my_repos` hides private repos unless `include_private` is a real `true`.
- Setup tips: the optional pip upgrade line (a new venv ships an old pip and prints a harmless warning) and the PowerShell `Set-ExecutionPolicy` fix for `activate`.
- Token section says `list_my_repos` needs a token and that a token can read private repos, so the other tools work on a private repo if asked.
- Added four example questions that I actually ran, new rows for `mcp_learning/` and `.env.example`, and more honest limits (small model forgets optional arguments, 5 page cap, search limit of 30 a minute).
- Checked it against the code: every tool in `server.py` is in the README, every path it mentions exists, no mention of any AI tool.

Learned:
- Docs go stale quickly. After adding a feature, check the README against the code, a small script can do it.
- Only write examples I really ran. Anything else is a guess.
- I did not re-run the from-scratch install test after these edits (the setup commands are the same apart from the two tips).

## Session 20: the same client against the GitHub server

The Phase 3 brief said to integrate GitHub, but my learning clients had only talked to the calculator. So I wrote `mcp_learning/06_github_client.py`.

- It is the same client code as `02` and `03`. The only change is the server file: `server.py` instead of `01_calculator_server.py`.
- It discovers the 7 tools at runtime (names, required and optional arguments), then calls `get_repo_summary` and `list_recent_commits` on python-sdk, and `get_repo_summary` on a repo that doesn't exist.
- The missing repo comes back as a normal result with `is_error: True` and the message "was not found", same pattern as the calculator's bad calls.

Learned:
- A client written once works with any MCP server. It was never told about GitHub, it learned the tools from `tools/list`.
- Required and optional arguments come straight from the Python function signatures: `search_issues` needs `owner`, `repo`, `query` and has optional `state`, `limit`, `sort`; `list_my_repos` needs nothing.
- A tool that returns a list comes back as one text block per item.
- Phase 3 is now covered end to end: concepts, calculator server and client, stdio and HTTP, raw messages, and the real GitHub server used by both a simple client and `chat.py` with the local model.

Commands: `python mcp_learning\06_github_client.py`

## Session 21: tests for chat.py

`chat.py` was the only file without tests, so I added `tests/test_chat.py` (23 tests). Since the code already existed, these tests describe what it does now, and I checked that they can actually fail.

- `to_ollama_tools`: wraps each MCP tool in the format Ollama expects, keeps the order, and turns a missing description into empty text.
- `clean_args`: keeps real arguments, drops made-up ones and `None`, but keeps `False`, `0` and empty text.
- `answer` (the tool loop): uses a fake Ollama (`httpx.MockTransport`) and a small fake MCP client. It covers a plain answer, one tool call, several calls in one message, joined text blocks, an unknown tool, history carrying over, and the stop after `MAX_ROUNDS`.
- The system prompt test checks that the `newest` sentence is still there, because the small model depends on it.

Checking the tests: I broke `chat.py` on purpose in 16 different ways (removed the `None` filter, sent raw arguments, ran only the first tool call, stopped saving history, and so on). All 16 made a test fail. After each run I put the file back, and `git status` showed it clean.

Learned:
- Passing tests only mean something if they fail when the code is wrong.
- A fake server for Ollama is just a function that returns canned replies, so the loop can be tested in a few seconds without the model.
- My first mutation script crashed halfway and left `chat.py` broken. Restoring from a saved copy in a `finally` block fixed that.

Noticed while reading, not changed: `main()` only catches `httpx.ConnectError`. If Ollama is running but the model is missing, it would probably end with a traceback instead of a clear message.

Commands: `python -m pytest -q tests\test_chat.py`

## Session 22: shared test helpers

Six test files each had their own copy of `use_fake_github` and `run`, and some also had identical copies of `reply_with` and `serve_pages`. I moved them into `tests/fake_github.py` and imported them where needed.

- Same 167 tests pass before and after, so nothing about the behaviour changed.
- About 145 duplicated lines are gone. If the way the fake GitHub is wired changes, there is now one place to edit.
- I left `capture_request`, `forbid_network` and the search version of `reply_with` in their own files, because they differ slightly between files. `test_server_privacy.py` and `test_chat.py` also keep their own fakes.

Checking it: I broke `serve_pages`, `run` and `reply_with` one at a time in the shared file, and each time tests failed. After restoring, all 167 passed again.

Learned:
- Merge only what is really identical. Helpers that look alike but differ a little should stay local, or the merge changes what the tests check.
- pytest puts the `tests` folder on the import path, so `from fake_github import ...` works without extra setup.
- A stray `cat` with no input in a shell command hangs waiting for stdin. I had to stop it and rerun.

Commands: `python -m pytest -q`

## Session 23: clear message when Ollama returns an error

In Session 21 I noticed that `chat.py` only handled `httpx.ConnectError`. I checked it for real by pointing it at a model that does not exist: it ended with a long traceback. Ollama does answer with a useful body, `{"error": "model 'x' not found"}`, but the code never read it.

- New `OllamaError`. `ask_ollama` raises it for any error status, using the text Ollama sent. A 404 also gets the fix (`ollama pull <model>`), and a body that is not JSON falls back to the HTTP status.
- A timeout gives a "took too long" message, because the 3B model on CPU can be slow.
- When a question fails, it is removed from the history, so the next question does not start from a half finished exchange.
- One-shot mode prints the message and exits with code 1. Interactive mode prints it and asks for the next question.

I wrote six tests first and saw them fail, then made them pass (173 tests now). Then I broke the new code on purpose in 7 ways (no rollback, no 404 hint, hint on every error, timeout not caught, error status ignored, error body ignored, no status fallback) and a test failed each time. I also ran it against the real Ollama with a missing model, and a normal question still worked.

Learned:
- Read the body of an error response, it often says exactly what is wrong.
- My first version called `sys.exit(1)` inside the `async with` blocks. The MCP client wrapped it in an exception group and printed a huge traceback. Returning an exit code from `main` and exiting after everything has closed fixed it.
- A test that only needs a status code and a body can use a plain `httpx.Response` in the fake transport, no real server needed.

Commands: `python -m pytest -q`, `python chat.py "question"`

## Session 24: tests on GitHub Actions

Until now the tests only ran on my machine. I added `.github/workflows/tests.yml` so GitHub runs them on every push to `main` and on every pull request.

- It checks out the repo, sets up Python (3.10 and 3.12), installs `requirements-dev.txt` and runs `python -m pytest -q`.
- No secrets are used. The tests use a fake GitHub and a fake Ollama, so they never need the token.
- `fail-fast` is off, so if one Python version fails I still see the result of the other.
- Version numbers are in quotes (`"3.10"`), otherwise YAML reads them as the number 3.1.

Before pushing I tested it the way CI would: a fresh clone, a new virtual environment, install, then pytest with no `.env` and no `GITHUB_TOKEN`. All 173 tests passed, so nothing depended on my local setup.

After the push the real run finished with success for both Python versions, on Linux. I checked it through the public Actions API, because I don't have the `gh` tool installed.

Learned:
- A CI run starts from nothing: no `.env`, no virtual environment, no files that are git-ignored. A fresh clone is the closest way to test that locally.
- Passing on Windows does not prove passing on Linux, so the first real run was worth waiting for.
- `on:` in the YAML file is read by some tools as the boolean `true`. It is only a quirk of the parser I used to check the file, GitHub reads it correctly.

Commands: `python -m pytest -q`, `git clone`, `python -m venv`

## Session 25: tests badge in the README

I added a status badge under the title in `README.md`. It is an image that GitHub draws from the latest run of `tests.yml`, and clicking it opens the workflow page.

- The badge address is `https://github.com/<user>/<repo>/actions/workflows/tests.yml/badge.svg`, so it follows the workflow by file name.
- Before committing I requested both addresses with curl: the image came back as an SVG that said "passing", and the workflow page returned 200. That way I did not push a broken image.
- If a push breaks a test, the badge turns red by itself, without any change to the README.

Learned:
- A badge is only a link to an image that GitHub generates, nothing runs in the README.
- It is worth checking that a link works before putting it on the front page of the repo.

Commands: `curl -s -o /dev/null -w "%{http_code}" <url>`

## Session 26: troubleshooting section in the README

Sessions 23 to 25 changed what the program prints when something goes wrong, so I wrote it down in the README as a "Troubleshooting" table: the message, what it means, and what to do.

- I copied the messages from the code (`chat.py` and `github_client.py`) instead of writing them from memory, then checked each one with grep so none of them is paraphrased. Ollama not running, model not installed, slow answers, bad token, missing token, rate limit, 403, repo not found and 422 are all covered.
- I also noticed that the README's own "Next" section still listed the `chat.py` tests and the shared test helpers, which were finished in Sessions 21 and 22. It now points to this notes file, so the list cannot go out of date again.

Learned:
- Documentation that quotes messages should be checked against the code, because the code is what users actually see.
- A "Next" list copied in two places gets stale in one of them. Keeping it in one place (this file) is easier.
- A 404 from GitHub can mean either a wrong name or a private repo the token cannot see, so the table says both.

Commands: `grep -cF "<message>" github_client.py chat.py`

## Session 27: tests for main() in chat.py

`main()` was the last untested part of `chat.py`. It starts a real MCP server and talks to a real Ollama, so I replaced both with fakes: a small fake `Client` that remembers how it was started, an httpx client that uses `MockTransport`, and `input` replaced by a list of typed lines (all with `monkeypatch`).

- One-shot mode: prints the answer and returns 0, joins the words into one question, prints no banner, and on an Ollama error prints the message and returns 1.
- Interactive mode: prints the tool list, quits on an empty line or a line with only spaces, keeps the history between questions, and keeps going after an Ollama error without sending the failed question again.
- Startup: `server.py` is started with the current Python and the right folder, and the server's tools are sent to Ollama.

The first run failed in four places with `assert None == 0`. Interactive mode ended by falling off the end of `main`, so it returned `None`. That happens to mean success in `sys.exit`, but it was by accident, so I added `return 0`.

Checking the tests: I broke `main()` in 16 ways (wrong exit codes, no `strip`, wrong server path or python, fresh history every question, and so on) and a test failed every time. One of my breaks did not change the behaviour at all (I added an unused lambda), so it showed as "missed". I redid it properly and it was caught. A "missed" result can mean a bad mutation, not only a weak test.

Not covered: the "Can't reach Ollama" message is under `if __name__ == "__main__"`, so these tests cannot reach it. It would need a subprocess test, which is slow for one `print`.

Learned:
- `monkeypatch.setattr("builtins.input", ...)` and `capsys` are enough to test an interactive loop.
- A function that sometimes returns a value and sometimes falls off the end is easy to get wrong. Returning the exit code explicitly is clearer.

Commands: `python -m pytest -q tests\test_chat.py`

## Session 28: Linux and macOS setup in the README

The README only had PowerShell commands, but GitHub Actions already runs the tests on Linux. I added a bash version of the setup next to the Windows one.

- `python3 -m venv .venv`, `source .venv/bin/activate`, then the same pip and `ollama pull` lines.
- A note to install Ollama from ollama.com/download first, and `ollama serve` if `ollama pull` cannot connect.
- The `.env` copy step now shows both `Copy-Item` and `cp`.
- The "Running it" and "Tests" blocks were labelled `powershell`, but the commands are the same everywhere, so they are now `bash` blocks with one sentence saying so.

I did not test the chat part on Linux or macOS, because I only have a Windows machine. The CI run proves that the tests and the pip install work on Linux, nothing more. So the README says that plainly, and does not claim that I tested it there.

Learned:
- The activate script is the main difference between systems: `.venv\Scripts\activate` on Windows, `source .venv/bin/activate` on Linux and macOS. The rest is the same.
- It is better to write what was checked and what was not than to let the README imply more.

Commands: `python3 -m venv .venv`, `source .venv/bin/activate`

## Session 29: MIT license

The repo had no license, which means that by default nobody else is allowed to reuse the code. I added the MIT license, a short and common one for small projects: others can use, copy and change the code, as long as they keep the copyright notice, and there is no warranty.

- New `LICENSE` file with the standard MIT text, year 2026 (the year of the first commit), and my GitHub name as the copyright holder.
- A short "License" section in the README that links to the file.
- GitHub recognises the file by its text, so the repo page now shows "MIT license".

Learned:
- A public repo without a license is visible, but not free to reuse. The license is what gives that permission.
- The copyright line names a person or a name I choose, so it is a decision for me, not something to copy from a template.

Commands: none, it is a text file.

## Session 30: testing the setup on Linux

The README had Linux commands that I had never run. Docker is installed here, so I started a clean `ubuntu:24.04` container (Python 3.12) and followed the README from `git clone`, with only git and python3 installed.

What worked: the clone, venv and pip install, all 182 tests, the MCP client against `server.py` with the real GitHub API, and `chat.py` answering a question with the real model. Ollama was not installed in the container. I forwarded `localhost:11434` in the container to the Ollama on my Windows PC with a small Python script.

Two problems showed up:
- On a fresh Ubuntu, `python3 -m venv .venv` stops with "ensurepip is not available" until `python3-venv` is installed. The README now has that step.
- With Ollama stopped, `chat.py` printed a long traceback and never the message "Can't reach Ollama". The handler at the bottom of the file caught `httpx.ConnectError`, but the MCP client wraps errors raised inside it in an exception group, so it never matched. It was dead code on every system, including Windows. In Session 26 I only checked that the message text existed in the code, not that the program could print it, so the README row for it described something that never happened.

The fix: I wrote 4 tests first (they failed), then `ask_ollama` started turning the connection error into the same `OllamaError` as the other failures, and I deleted the dead handler. One-shot mode prints the message and exits with 1, interactive mode prints it and keeps asking. I checked it on Windows (closed port) and on Linux (no Ollama). 186 tests pass.

Learned:
- Check that a message can actually be reached, not only that it exists in the code. The only way I found this was to run the failing case.
- Errors raised inside `async with` blocks of the MCP client can come out wrapped in an exception group, so `except SomeError` outside the block may not match. Handling it where the error starts is safer.
- My first try to give the container the fixed file used a bind mount that arrived as an empty directory, so that run tested the old code. Reading the start of the output showed it, and sending the file through the script worked.
- I tested in a Linux container, not on a real Linux or macOS computer, so the README says exactly that. macOS is still untested.

Commands: `docker run --rm -i ubuntu:24.04 bash -s < script.sh`, `python3 -m venv .venv`, `source .venv/bin/activate`

## Session 31: Phase 4 starts, get_repositories

The Phase 4 brief lists nine tools. Five of them already exist under other names, so I compared the list with the server before writing anything:

| Brief | Already in the server |
|---|---|
| `get_repositories` | only `list_my_repos` (my own repos), so a new tool is needed |
| `list_issues` | `list_open_issues` |
| `search_issues` | `search_issues` |
| `get_commits` | `list_recent_commits` |
| `get_branches` | `list_branches` |
| `get_issue_counts`, `get_issue_details`, `get_pull_requests`, `get_file_content` | new |

I kept the existing names. They have tests, README text and a sentence in the model's prompt behind them, and renaming only to match the brief would break all of that. The new tools are built in the brief's order, one at a time.

**`get_repositories(owner, limit=30, sort="updated")`**
- Calls `GET /users/{owner}/repos`. I checked with curl first: this also works for organizations, and a name that does not exist gives 404.
- `sort` is updated, created, pushed or name. GitHub answers 200 even for `sort=stars` and just ignores it, so a made-up sort would look like it worked. The tool checks the value itself.
- Only public repos: GitHub lists only public ones for someone else's account, and the code also drops any private item, like `list_my_repos` does.
- A missing account says "User or organization 'x' was not found." The old text would have been "Repository 'x/' was not found."
- Owner and limit are validated before any request.

I wrote 40 tests first and watched them fail, then made them pass (226 now). I broke the new code on purpose in 13 ways (private repos shown, no validation, wrong endpoint, one page only, limit ignored, wrong 404 text and so on) and a test failed every time.

The repo row and the paging loop were copied in `list_my_repos`, so I moved them into `_repo_row` and `_collect_repos` and both tools use them now. The old `list_my_repos` tests still pass, which is what proves the refactor did not change it.

Live checks: through a real MCP client the tool returned the first repos of `modelcontextprotocol`, my own repos sorted by name, and readable errors for a missing account, a bad sort, a bad owner and a limit that is too big. With the local model, "List 3 repositories of the organization modelcontextprotocol" used `get_repositories` and "List my 3 most recently updated repositories" used `list_my_repos`.

Learned:
- Compare a new list of requirements with what already exists before building, because half of it was done.
- GitHub ignores parameters it does not know instead of refusing them, so the tool must validate its own inputs.
- One repo of mine that was private on 2026-12-14 was listed as public on 2026-12-17. Unauthenticated GitHub confirmed it, so the tool was right and my note was out of date. Check the live state before calling something a leak.
- Two copies of the same loop become three quickly. Moving it into a helper once there is a second user is worth it, as long as the old tests stay green.

Commands: `python -m pytest -q`, `curl -s -D - https://api.github.com/users/<name>/repos?per_page=2`

## Session 32: get_issue_counts

The brief says pull requests must not be counted as issues. I measured first how big the problem is on `modelcontextprotocol/python-sdk`:

| What | Number |
|---|---|
| `open_issues_count` in the repo endpoint | 195 |
| search `is:issue state:open` | 132 |
| search `is:pr state:open` | 63 |

132 + 63 = 195, so the repo endpoint mixes issues and pull requests. That number is not an issue count.

**`get_issue_counts(owner, repo)`** returns `repository`, `issues_enabled`, `open`, `closed` and `total`.
- First `GET /repos/{owner}/{repo}`: gives a clear "Repository 'x/y' was not found." and tells if issues are turned off (then the counts are 0 and no search is made).
- Then two searches, `repo:o/r is:issue state:open` and `state:closed`, with `per_page=1`, because only `total_count` is needed. `is:issue` is what keeps pull requests out.
- If GitHub says `incomplete_results` (the search timed out), the tool gives an error and not a number that may be too low.
- Owner and repo are checked against a plain-name pattern before they go into the search text, same as `search_issues`.

I wrote 22 tests first and watched them fail, then made them pass. I broke the new code in 13 ways (no `is:issue`, `is:pr` instead, using the repo's own count, search not limited to the repo, wrong state, no validation and so on) and a test failed every time. With the live server the tool returned 132 open and 1380 closed, the same as curl. The local model called it for "How many open issues does modelcontextprotocol/python-sdk have?" twice and answered 132 both times.

**A mistake of mine from earlier:** `get_repo_summary` returned the mixed number as `open_issues`, so a model could answer 195 when asked for issues. No test looked at that field, which is why nobody noticed. I added a test first, then renamed the field to `open_issues_and_prs`, and the tool description now says it is not the issue count and points to `get_issue_counts`. Asked to summarize the repo and give the open issues, the model now called both tools and used the right number.

The README had a wrong limit: GitHub search allows 30 requests a minute with a token and only 10 without. `get_issue_counts` uses two searches per call, so without a token it can be called about 5 times a minute.

Learned:
- Measure a trap before writing code for it. 195 against 132 made the fix concrete.
- A field that looks like the answer to a question (`open_issues`) will be used as the answer. Naming matters as much as the value.
- A field no test looks at can be wrong for weeks. After finding one, add the test first.
- The 3B model still garbles numbers when it rewrites them (it said 251,086 stars for about 25,176), so tool output is right and the wording needs checking.

Commands: `curl -s "https://api.github.com/search/issues?q=repo:o/r+is:issue+state:open&per_page=1"`, `python -m pytest -q`

## Session 33: get_issue_details

Phase 4, tool 3. **`get_issue_details(owner, repo, number)`** returns one issue: number, title, state, state reason, author, labels (names), assignees (logins), milestone, comment count, dates, link and the text.

It calls `GET /repos/{owner}/{repo}/issues/{number}`. I probed GitHub with curl before writing code and found three things that shaped the tool:
- The endpoint also answers for pull requests (they carry a `pull_request` key), so the tool refuses them with "#N in o/r is a pull request, not an issue."
- A missing issue and a missing repo are both a plain 404. To tell them apart the tool makes one extra request, only after a 404: if the repo exists it says "Issue #N was not found in o/r", otherwise "Repository 'o/r' was not found."
- Issue #1 of python-sdk answered **410 Gone** ("This issue was deleted"). My error handling had no case for it, it would have said "unexpected status". Now it says "Issue #1 in o/r was deleted or moved."

To tell these cases apart without matching on message text I added two small exception types, `GitHubNotFound` and `GitHubGone`, both subclasses of `GitHubError`, so all the old code and tests keep working.

Real issue texts are 2,000 to 4,000 characters and the local model has little room, so the text is cut at `MAX_BODY_CHARS = 2000` and `body_truncated` says if it happened. The number must be a real whole number of 1 or more. `True` is refused on purpose: in Python `True` is an `int` and would otherwise mean issue 1.

I wrote 31 tests first and watched them fail (280 pass now). I broke the code in 18 ways and a test failed every time. My script stopped once because one pattern I searched for appeared in three places, and the file was restored by the `finally` block, so I made the pattern specific and ran the rest.

Live checks through a real client: a normal issue, a deleted one, a missing one, a pull request, a missing repo, number 0, the text `"4131"` (the SDK turns it into a number, good for a small model that sends numbers as text) and 1.5 (refused by the SDK). With the local model, "Show me the details of issue 4131 ... who opened it and how many comments" gave the right author and 1 comment, and for pull request number 4123 it said it was a pull request and not an issue.

README: the tool row, and three new rows in the Troubleshooting table for the new messages.

Learned:
- Probe the real API for edge cases before designing. The 410 only showed up because the first issue I tried happened to be deleted.
- One status code can mean two things (404 for issue or repo). A second request only on the error path costs nothing in the normal case.
- Subclassing the error type is a clean way to branch on the kind of failure, and nothing that catches the base class breaks.
- `True` passing as the number 1 is an old Python surprise, worth a test.

Commands: `curl -s https://api.github.com/repos/<owner>/<repo>/issues/<n>`, `python -m pytest -q`

## Session 34: get_pull_requests

Phase 4, tool 4. **`get_pull_requests(owner, repo, state="open", limit=10)`** lists pull requests, newest first. It calls `GET /repos/{owner}/{repo}/pulls`, the real pull request endpoint, so nothing is mixed with issues.

Each pull request has: number, title, `state`, draft flag, author, head branch (the changes), base branch (where they would go), labels, dates and link.

What I found by looking at real data first:
- The list has no `merged` flag. A closed pull request is either merged or closed without merging, and the only difference is `merged_at`. So the tool shows `state` as **open, merged or closed** (closed means not merged), which gives one clear answer to "was it merged?".
- GitHub answers 200 for `state=bogus` and ignores it, same trap as with `sort=stars`. The tool checks `state` itself (open, closed or all, capitals and spaces allowed) and refuses `merged` as an input.
- `per_page=100` works, so one request returns up to 100. Nothing is filtered out (unlike issues, where pull requests had to be skipped), so I did not need a page loop: `limit` is sent as `per_page` and the cap is 100. A test checks that it is a single request.
- `limit` must be a real whole number of 1 to 100. `True` is refused, same reason as the issue number.

I wrote 41 tests first and watched them fail. I broke the code in 20 ways (merged shown as closed or the other way, draft dropped, state not checked, bool limit accepted, per_page fixed, result not capped, oldest first, wrong endpoint, head and base swapped, and so on) and a test failed every time. Live through a real client the tool showed #4123, #4122 and #4121 as `merged` and #4139 as `closed` in the same list.

**Two problems with the local model came out of testing it:**
1. **Empty results made the model invent things.** A repo with no pull requests gives an empty list, which reaches the model as no text at all. In one run it made up pull requests #15, #16 and #17. Fix in `chat.py`: an empty result is now sent as an explicit message, "No results. The tool worked and the list is empty. Tell the user nothing was found, do not make up items." I wrote the test first, and breaking the fix made it fail. After the fix the model answered "no open pull requests" every time it called the tool. This helps all the list tools, not only this one.
2. **The model sometimes writes the tool call as text.** For "List the open pull requests in ..." it printed `{"name":"list_pull_requests",...}` instead of calling a tool, with a name that does not exist. That happened in about half of about a dozen runs, and much less with "Are there any open pull requests in ...?". I tried one extra sentence in the system prompt ("always make a real tool call, never write it as text, use only the tool names you were given"): 1 call in 6 runs, so no improvement, and I did not keep it. I put it in the README under Limits instead.

Learned:
- Look at what the list endpoint really returns before designing the output. The missing `merged` flag changed the design.
- A model fills silence. Empty results must be said out loud.
- Test a prompt change before keeping it, and keep the negative result too. The earlier `sort=newest` sentence worked, this one did not.
- A fix in the client (`chat.py`) can be better than a fix in the tool when the problem is how the model reads the answer.

Commands: `curl -s "https://api.github.com/repos/<owner>/<repo>/pulls?state=all&per_page=40"`, `python -m pytest -q`

## Session 35: get_file_content

Phase 4, tool 5, the last new one. **`get_file_content(owner, repo, path="", ref=None)`** reads a text file, or lists a folder, through `GET /repos/{owner}/{repo}/contents/{path}?ref=...`.

The same URL answers differently depending on what the path is, so the tool handles each case:
- **File:** GitHub sends the content base64 encoded, with line breaks inside. The tool decodes it, shows at most 6000 characters and says `truncated` if it cut. `size` is the real size in bytes.
- **Folder:** a list of entries (name, `file` or `directory`, size), at most 100, with the real `entry_count`. An empty `path` lists the top folder of the repo.
- **Binary file** (a null byte in it) or text that is not UTF-8: refused with a clear message instead of garbage. I checked it with a real PNG from CPython.
- **Over 1 MB:** GitHub sends no content for those, so the tool refuses by the size before decoding.
- **Symlink, submodule, or a kind it does not know:** a clear message.
- **`ref`:** a branch, tag or commit. Reading `pyproject.toml` at `v1.0.0` gave the old 1,716 byte file, the current one is 13,178 bytes.

**The path goes into a URL, so it is checked:** no `..`, `.` or empty parts (`//`), no backslash or control characters, at most 500 characters, and slashes at both ends are ignored. Special characters like a space, `#` and `?` are percent-encoded, so `my file#1.md` is a file name and not a URL fragment. `ref` can only have letters, numbers and `. _ - /`, no `..`, at most 200 characters.

**Missing things:** a missing repo, a missing path and a missing branch are all the same plain 404, and my error layer would have said "Repository was not found" for all three, which is wrong when only the path is bad. So after a 404 the tool looks the repo up: if it is gone it says so, otherwise it says "Path 'x' was not found in o/r" and, if a ref was given, that the branch, tag or commit name may also be wrong. Same idea as `get_issue_details`.

I wrote 61 tests first and watched them fail (386 pass now). Then I broke the code in 33 ways. **Three were missed**, which showed my tests were too loose:
- the size: with plain ASCII text characters and bytes are the same number, so replacing the byte size by the character count passed. I added a test with `é`, two bytes each.
- symlink and submodule: deleting the special cases still produced a generic message containing the word "symlink", and my test only matched the word. Now the tests check the exact message with the link target.
After tightening them all 33 breaks were caught.

Live through a real client: 14 cases (small and long file, top folder, sub folder, `.github/workflows`, an old tag, a real binary file, missing path, missing branch, missing repo, `..`, a bad ref, my LICENSE, and `.env`, which GitHub says does not exist in my repo, so the token file is not committed). With the local model: it listed the `docs` folder correctly, found the copyright holder in my LICENSE, and read the build backend and name from `pyproject.toml` at a tag.

My own test had a bug as well: the helper `file_payload(content=...)` clashed with an override `content=""`, so one test failed with a `TypeError` that had nothing to do with the code. I changed how that payload is built.

Learned:
- One endpoint can return a list or an object, so check the shape before using it.
- Anything that goes into a URL must be checked and encoded, even if it comes from a trusted model.
- A missed break is a gap in the tests, not a result to explain away. Matching a single word in an error message is too weak.
- This tool can read the text of files in private repos if the token can see them, same as the other tools can read private repo data when asked by name. The README now says it and tells to give the token only access I am fine with.

Commands: `curl -s "https://api.github.com/repos/<o>/<r>/contents/<path>?ref=<ref>"`, `python -m pytest -q`

## Session 36: list_issues with a state option

The brief's `list_issues` was my `list_open_issues`, which only showed open issues. I added a `state` option (open, closed or all).

**The rename.** A tool called `list_open_issues` that accepts `state="closed"` would contradict its own name, and the model reads names. I looked at where the name was used: only the client function, the server tool, one test file and one README row. So I renamed it to `list_issues`, which is also the brief's name, and moved the test file with `git mv`. Keeping both names would have given the small model two tools to confuse. (The older sessions in these notes still say `list_open_issues`, that is what it was called then.)

What changed in the tool:
- `state` is open (default), closed or all, capitals and spaces allowed. GitHub answers 200 and ignores a state it does not know, so the tool checks it itself.
- Each issue now has its `state`, and `closed_at`. Without `closed_at` the model said "closed on 2026-12-15" using `updated_at`, which is a guess that can be wrong.
- Pull requests are still left out and the paging loop is unchanged.
- It did not check `owner` and `repo` before putting them into the URL, the newer tools do. Now it does. `limit` must be a real whole number (`True` is refused).

I wrote 25 tests first (they failed), then made them pass. I broke the code in 14 ways (state ignored, not checked, not normalised, `merged` accepted, pull requests included, state field dropped, names not checked, bool limit, one page only and so on) and a test failed every time. My script stopped once because a search pattern matched two functions, and the `finally` block restored the file.

**A problem I found in my own earlier work.** When I asked the local model "What are the latest 3 open issues in modelcontextprotocol/python-sdk?", it called `search_issues` with an empty search text. That failed, and then it made things up: fake issue links from 2023 in one run, and "there are currently no open issues" in another, which is false. The cause was the sentence I added to the system prompt in Session 17: "When the user asks for the newest or latest issues, call search_issues with sort set to newest." That was fine for the question I tested then (it had a search word), but `search_issues` needs search words and `list_issues` is already newest first.

I tested a new sentence before adopting it, on 3 questions, 2 runs each: "To list issues, call list_issues, it already shows the newest first. Use search_issues only when the user gives words to search for, and then set sort to newest if they want the newest matches." Result: 6 of 6 correct (both plain questions used `list_issues`, the question with the word "timeout" used `search_issues` with `sort=newest`). With the old sentence both plain questions failed. I wrote the tests for the new wording first and saw them fail, then changed the prompt. The real `chat.py` then answered the two failing questions correctly, with the real issue numbers.

Learned:
- A prompt rule is code that can go stale. When the tools change (a new `list_issues`, a tool that needs a query), the rules about which tool to use have to be rechecked with the model.
- Test the model on questions in different shapes, with and without the keyword. My first test had a keyword and hid the problem for several sessions.
- When a tool returns an error, the small model may invent an answer. The prompt tells it not to, and it does not always listen.
- If a field is missing, the model fills it in. Return `closed_at` and it does not need to guess.
- A name is part of the interface. Renaming is cheap when you know every place the name is used.

Commands: `git mv`, `python -m pytest -q`, `python chat.py "..."`

## Session 37: final review of Phase 4

Task for today: check all the tools against the Phase 4 brief, one last time, and fix what I find.

What I checked and what I found:
- Read-only: there is one `await client.get(` in `github_client.py`, no post/put/patch/delete, redirects are off. The token only goes in the Authorization header to api.github.com.
- Input checks were not the same everywhere. The three oldest tools (`get_repo_summary`, `list_recent_commits`, `list_branches`) did not check owner and repo at all. Worse, no tool refused `..` or `.`. httpx folds `..` in a URL path, so `/repos/../user/issues` becomes `/user/issues`, a different endpoint. A name with a newline at the end also got through, because regex `$` matches before a trailing newline. Limits accepted `True` and text when the function was called directly.
- Fix: three shared helpers (`_check_names`, `_check_owner`, `_check_limit`), `fullmatch` instead of `match`, and `.` / `..` refused. Every tool uses them now.
- New `tests/test_all_tools.py` runs the same hostile names, limits and error codes (401, 403, 429, 404, 500, no network) against every tool through the real MCP layer. It also checks that the token never shows in a message or URL, that only GET goes to https api.github.com, and that every tool is in the README. 544 checks. I first saw 157 of them fail, then fixed the code. Then I broke the helpers on purpose 29 times and every break was caught. The full suite has 961 tests.
- Secret scan over all commits: no token-shaped text, the real token is in no tracked file, `.env` is ignored.
- Pagination: `list_issues`, `list_branches`, `get_repositories` and `list_my_repos` loop over pages (at most 5 pages of 100). `get_pull_requests`, `search_issues` and `list_recent_commits` use one request with `per_page` set to the limit. Directories in `get_file_content` stop at 100 entries and say so.
- Names: the brief says `get_commits` and `get_branches`, mine are `list_recent_commits` and `list_branches`. I kept mine because they say what the tool does (only the newest commits, only 100 branches). Easy to rename if I want the exact names.

End to end with `llama3.2:3b`, 13 questions (one per tool, plus a missing repo and a pull request number asked as an issue): 12 right at the first try. The miss: for "newest open pull requests" the model wrote a tool call as plain text with an invented name (`list_pull_requests`) and used no tool. This is the known 3B quirk from the README. One more answer was wrong at first (`search_issues` was the right tool but the answer said the data was empty); I asked it three more times and all three were correct, and calling the tool myself gave the right data, so it was the model and not the code.

Learned:
- Check the same rules in every tool with one test that loops over all of them. Per-tool tests missed the old tools.
- A library can change a URL silently. Validate names before they are put in a path.
- A model failure is not always a code failure. Rerun and call the tool directly before changing code.

Commands: `python -m pytest -q`, `git log -p -S`, `python chat.py "..."`

## Session 38: rename two tools to the names in the brief

Task for today: `list_recent_commits` is now `get_commits` and `list_branches` is now `get_branches`, the names the Phase 4 brief uses.

What changed: the functions in `github_client.py` and `server.py`, the README tools table, the Phase 3 script `mcp_learning/06_github_client.py` (it calls the tool by name, so it would have broken), and the tests. The two test files were renamed with `git mv` to `test_get_commits.py` and `test_get_branches.py`. The older sessions in these notes still use the old names on purpose, because that is what the tools were called then.

How I checked it: a search over the repo for the old names (only these notes are left), all 961 tests, and the local model on one commits question and one branches question, two runs each. It picked the new tool name every time. One run hit a GitHub connection timeout and the error message was shown correctly.

Learned:
- A name used as a string (the Phase 3 script, the audit table in the tests) is not found by the editor's rename, so search the whole repo for it.
- The docstrings do not name the tool, so the model had nothing stale to follow.

Commands: `git mv`, `python -m pytest -q`, `python chat.py "..."`

## Session 39: repository tools (Phase 4, group 1)

The new Phase 4 brief lists 19 tools in groups. I had 12, so I build the missing ones group by group, each on its own branch. Group 1 is the repository tools.

- `get_repository_details`: this is `get_repo_summary` under the name of the brief. Same fields, so nothing new to build. Two tools for the same thing would only confuse the small model.
- `search_repositories(query, sort, limit)`: calls `/search/repositories`. Only public repos are searched: the code adds `is:public` to the text, and refuses any `is:` filter from the user, because `is:private` would undo it. Filters like `language:python` or `stars:>1000` are allowed. A private repo that still shows up in the answer is dropped, like in the other repo lists.
- `get_repository_languages(owner, repo)`: calls `/repos/{owner}/{repo}/languages` and turns the bytes into percent, biggest first. A repo with no code gives an empty list and no division by zero.

I wrote 39 tests first and watched them fail, then wrote the code. The audit in `tests/test_all_tools.py` includes both tools, so they get the same name, limit, error and token checks as the others (1066 tests now). I broke the new code 10 ways on purpose (no `is:public`, no `is:` check, private repos not dropped, wrong sort order, wrong rounding, wrong endpoint, and so on) and the tests caught every one. A live call through a real MCP client worked, also for the error cases.

I could not run the local model on the new tools today: Ollama failed to load the model because the PC had only 0.7 GB of free memory (Docker's WSL VM and Chrome were using it). I will run the questions when memory is free.

Learned:
- A rename can be the right way to "add" a tool from a brief, if the tool already exists.
- A filter in a search text can undo another filter, so the allowed filters need a list and not only a check on the start.

Commands: `python -m pytest -q`, `git switch -c`

## Session 40: issue tools (Phase 4, group 2)

Three tools that all read the same GitHub endpoint, `/repos/{owner}/{repo}/issues`, with different filters:
- `get_issues_by_label(owner, repo, label, state, limit)`: GitHub filters by `labels` itself. I allow exactly one label, because a comma means "all of these labels" to GitHub, and refuse empty, too long (over 100) or non-printable text.
- `get_issues_by_assignee(owner, repo, assignee, state, limit)`: the name must be a plain user name. `none` is a real GitHub value for issues nobody is assigned to. `*` is refused.
- `get_old_issues(owner, repo, days=90, limit)`: open issues created at least `days` days ago, oldest first, each with `age_days`. I ask GitHub for open issues sorted by creation date, oldest first, so the walk over the pages can stop at the first issue that is too new. This needs one request in most repos, and the search API (30 per minute with a token, 10 without) is not used. I chose "created" and not "last updated" as the meaning of old, and the tool description says so.

I did not copy the paging loop of `list_issues` three times. It moved into `_collect_issues` (skips pull requests, follows pages, optional early stop), and `_issue_row` builds the result. `list_issues` uses both now. All issue results got a new field, `assignees`, so the assignee tool can show who has the issue. The clock is in one small function (`_now`) so the tests can fix the time.

Tests: 46 new ones in `tests/test_issue_filters.py`, written first. The three tools are also in the all-tools audit. 1284 tests pass. I broke the code 15 ways on purpose. Two breaks were missed at first (the early stop of the page walk, and an issue exactly `days` old, `<` against `<=`). The tests were too loose, so I made them stricter and all 15 are caught now. Live calls through an MCP client worked, also for a label nobody uses (empty list), a bad assignee and a missing repo.

Still open: the local model could not load again (about 1.4 GB of free memory), so the questions for groups 1 and 2 have not been tried with it yet.

Learned:
- When a tool is a filter on an endpoint I already use, move the shared loop into a helper first. The three new tools are about 8 lines each.
- A test with an exact boundary (`<` or `<=`) is worth writing every time there is a number of days or a limit.
- The test data of a sorted list has to be sorted too. Two of my first failures were in my fake data, not in the code.

Commands: `git switch -c`, `python -m pytest -q`

## Session 41: pull request tools (Phase 4, group 3)

- `get_pull_request_details(owner, repo, number)`: reads `/pulls/{number}`. It has what the list does not: requested reviewers, `mergeable` (can be null while GitHub is still working it out, so I do not turn it into false), number of commits, added and deleted lines, changed files, comment counts, who merged it, and the text cut at 2000 characters. State is open, merged or closed, same rule as in `get_pull_requests`. A pull request from a deleted fork has no head repository, so `head_repo` can be null.
- `get_pull_request_files(owner, repo, number, limit=30)`: reads `/pulls/{number}/files`, one request with `per_page=limit` (up to 100). Each file has status, added and deleted lines and the old name when renamed. I left out the diff text (`patch`): it is large and the small model cannot use it. A later tool could add it for one file.
- A missing number gives a 404, same as a missing repo, so both tools look at the repo once to say which one is missing. The message for a missing pull request also points to `get_issue_details`, because people mix up the two numbers.

Three things were the same in `get_issue_details`, so they moved into helpers used by both: `_check_number`, `_cut_text` and `_get_or_explain` (the 404/410 explanation). The old issue tests did not change and still pass.

Tests: 30 new ones in `tests/test_pull_request_tools.py`, written first, and both tools are in the all-tools audit (1420 tests pass). I broke the new code 15 ways on purpose and all were caught on the first try. Live calls through an MCP client worked on a merged pull request, an issue number given as a pull request, a number that does not exist and a missing repo.

Local model: still could not load (out of memory, Docker's VM and Chrome use the RAM), so groups 1 to 3 are not tried with it yet.

Learned:
- Two tools that look the same up in the same way are the moment to make a helper, not the third time.
- The pull request list and the single pull request return different fields, so read the single one too.

Commands: `git switch -c`, `python -m pytest -q`

## Session 42: commit and code tools (Phase 4, group 4)

- `get_commit_details(owner, repo, ref=None, limit=30)`: reads `/commits/{ref}`. `ref` is a hash (short or full), a branch or a tag; empty means `HEAD`, the latest commit. It returns the full message (cut at 2000), author, date, number of parents (2 or more is a merge), added and deleted lines, and the changed files without the diff. The file list is cut at `limit` and says so with `files_total` and `files_truncated`. The ref goes into the URL path, so it has the same check as `get_file_content` (letters, numbers, `. _ - /`, no `..`), and `?`, `#` and `%` are refused.
- `search_code(owner, repo, query, limit=10)`: reads `/search/code`. The repository is always added to the query as `repo:owner/repo`, and a `repo:`, `org:`, `user:` or `is:` filter from the user is refused, like in `search_issues`. GitHub only answers code searches for signed-in requests, so the tool says "needs a GITHUB_TOKEN" before sending anything (same as `list_my_repos`). GitHub also limits the whole query to 256 characters, including the `repo:` part, so I check that. Results are file paths and links, no code snippets (those need a special Accept header, maybe later). `incomplete_results` is passed on so the model can say when GitHub gave only part of the matches. Only the default branch is searched, and the limit is about 10 code searches a minute; the README says so.

Found while trying it live: a commit hash that does not exist gets a 422 from GitHub, not a 404, and my generic 422 message talked about "search text". I added a small `GitHubUnprocessable` error type and a `unprocessable` message in `_get_or_explain`, so the answer is now "Commit 'deadbee' was not found in owner/repo."

The file rows of pull requests and commits come from one helper (`_changed_file_row`), so both show the same fields.

Tests: 44 new ones in `tests/test_commit_and_code_tools.py`, written first; both tools are in the all-tools audit (the no-token test skips the two tools that need a token). 1577 tests pass. I broke the code 19 ways on purpose and every break was caught. Live calls worked on a short hash, `HEAD`, a tag (`v1.0.0`), a missing hash, a code search and a refused `repo:` filter.

All 19 tools of the Phase 4 brief exist now. Still open: the local model questions for groups 1 to 4 (the model could not load, the PC had too little free memory), and the typed (Pydantic) results.

Learned:
- Try the error cases against the real API, not only the happy path. The 422 for an unknown hash was not in any docs I had read.
- Each GitHub search endpoint has its own rules (login needed, length limit, rate limit), so each search tool needs its own checks.

Commands: `git switch -c`, `python -m pytest -q`

## Session 43: typed results with Pydantic

The Phase 4 brief asks for typed request and response structures. Until now every tool returned plain dicts, so the shape of an answer was only visible by reading the code that builds it.

What I did:
- New `models.py`: one Pydantic model per kind of answer (`RepositoryDetails`, `IssueRow`, `PullRequestDetails`, `CommitDetails`, `FileContent`, `DirectoryListing`, ... 25 classes). Every field is required (a value can still be `None`), and a field that is not listed is an error (`extra="forbid"`). Pull request state is a `Literal` of `open`, `merged`, `closed`.
- `github_client.py`: a small `@_typed` decorator on each of the 20 tool functions. It reads the return annotation of the function and checks the result against it. The code that maps GitHub's JSON to our fields did not change, only the return types did. If the data does not fit, the tool says "GitHub sent data in a form this tool does not know." and not a pydantic traceback (only `ToolError` messages reach the model).
- `server.py`: the tools return the same models, so the MCP layer now publishes an output schema for each tool. Before, only the tools that returned a list had one (11 of 21), now all 21 have one, and none of them is "an object with anything in it".
- `requirements.txt`: `pydantic>=2.0`. It came in through `mcp` before, now the code imports it directly, so it is written down.

What did not change: the text a tool sends back is the same JSON as before (I compared the old and the new code on five tools), so `chat.py` and the model see no difference. The 1577 existing tests passed with one change: the test helper `run()` turns models back into plain dicts, so the old comparisons still work.

Request types: the arguments are still checked by my own functions (`_check_limit`, `_check_names`, ...) and not by `Field(ge=1, le=30)`. The tests and the README promise exact messages like "limit must be between 1 and 30", and Pydantic would give its own text, so I kept one place for the rules. The MCP layer already reads the Python type hints of the arguments.

Tests: `tests/test_models.py`, 67 new ones. Every client tool has the decorator and a model return type, every server tool publishes a schema made from a model, and client and server use the same model for each tool. A model rejects unknown and missing fields. A wrong-shaped answer becomes a `GitHubError`. I broke the typing 10 ways on purpose (decorator removed from three tools, annotation changed back to `dict` in client and in server, a union reduced to one type, `extra="allow"`, a `Literal` loosened, a made-up required field, and the error wrapper removed) and all were caught. 1644 tests pass.

Local model: still not tried with the new tools (no memory for Ollama). Because the tool text is unchanged this change cannot break it, but the questions for the new tools are still open.

Learned:
- A decorator that reads the return annotation keeps the type in one place. The annotation is the documentation, and the check cannot drift from it.
- With `extra="forbid"` and required fields, the model fails loudly when GitHub changes its answer, which beats a silently missing field.
- Check the output of the old and the new code side by side before you say a refactor changed nothing.

Commands: `git switch -c`, `python -m pytest -q`, `git stash`

## Session 44: rate limits, tools package, documentation

Phase 4 check against the brief: all 19 requested tools already existed, so I audited instead of rebuilding.

What I did:
- `github_client.py`: a 403 or 429 is now one of three things: primary limit (message has the reset time), secondary limit (retry-after seconds) or a plain permission refusal. Header values are checked to be whole numbers first. Tests in `tests/test_rate_limits.py` (PR #1).
- `docs/api-documentation/tools.md`: generated from the registered tools by `scripts/generate_tool_docs.py`, a test fails when it is out of date (PR #1).
- `server.py` split into `tools/repositories.py`, `issues.py`, `pull_requests.py` and `code.py`. `tools/errors.py` has one `tool_errors` decorator instead of the same try/except in 20 tools (PR #2).
- Token audit: no logging anywhere, the token only goes into the Authorization header, and existing tests check it is not in any error message. Nothing to fix.
- New: `CHANGELOG.md`, `docs/architecture/overview.md`, `docs/api-documentation/README.md`.

Tests: 1679 pass after every step.

Learned:
- `functools.wraps` keeps the signature and return annotation, so MCP still builds the same input and output schema from a wrapped function.
- The generated docs test is a cheap proof that a refactor did not change what the model sees.
- Stacked pull requests: the second PR targets the first branch so its diff shows only its own change.

Commands: `git switch -c`, `gh pr create --base`

## Session 45: tool descriptions for the 3B model, merging Phase 4

What I did:
- Merged the four open pull requests in order (#1 rate limits, #2 tools package, #3 documentation, #4 UTF-8 fix). 1680 tests pass on `main`.
- Ran real questions through the local model. One of five worked, and one crash was my bug: `print` on the Windows console failed on characters outside cp1252 (fixed in #4).
- `scripts/eval_tool_selection.py`: asks the model each question with the real tools and counts the first tool it picks. Nothing is run, only Ollama.
- Baseline: 22 of 48 (45%). Most misses were "no tool call", not a wrong tool. The tool text was about 4000 tokens, with owner and repo explained 20 times.
- Rewrote the 20 descriptions: start with "Use it for <the question>", name the neighbouring tool, keep only argument hints the names do not give. Text went from about 10000 to 5000 characters.
- After: 47 of 48 (97%) on the same questions. On 16 differently worded questions: 42 of 48 (87%). The difference is what tuning on my own wording bought.

Still wrong: "how popular is X and what license" goes to `search_repositories` (3 of 3), "what is octocat working on" to the assignee tool only 1 of 3. I did not tune on the reworded set, because then it would stop being a test.

Tests: 1679 pass, the generated docs file is regenerated.

Learned:
- Measure first: the baseline showed the problem was missing tool calls, not wrong ones, so shorter text was the right lever.
- A second set of differently worded questions shows how much of a score is tuning. Here about 10 points.
- A model that is told when to use a tool, and which tool to use instead, picks better than one that is only told what the tool returns.

Commands: `gh pr merge --merge`, `gh pr edit --base`, `git worktree add`

## Session 46: Docker support

What I did:
- `Dockerfile` (python:3.12-slim, non-root user `app`, only runtime dependencies), `.dockerignore` as an allowlist so `.env` can never get into the image, `docker-compose.yml` with `server`, `ollama` and `chat` services (each behind a profile, read-only filesystem, all capabilities dropped).
- `chat.py`: `OLLAMA_URL` and `OLLAMA_MODEL` from the environment, and `GITHUB_TOKEN` handed to the server process. The MCP stdio client gives a child process only a few safe variables, so without this the token would not reach the server in a container (locally it worked only because `github_client.py` loads `.env`).
- `scripts/docker_smoke_test.py` runs the real image over stdio: 21 tools, `hello` answers, no `.env` inside. A CI job builds the image and runs it.

Checked for real: image builds (242 MB), smoke test passes, `docker compose run --rm -T server` made a real GitHub call (stars of python-sdk) and `list_my_repos`, which needs the token, worked with the read-only filesystem. Not checked: the `ollama` and `chat` services were only validated with `docker compose config`, I did not download the ollama image (it is large and the C: drive has little space).

Correction to session 44: I wrote "no logging anywhere". The `httpx` library logs every request URL at INFO level to stderr. No headers are logged, so no token, but the sentence was too strong. `docs/architecture/overview.md` now says it correctly.

Learned:
- An allowlist `.dockerignore` (`*` then `!file`) is safer than a blocklist, a new secret file is excluded by default.
- A stdio MCP server in Docker needs `-i`, and nothing else may write to stdout, or the protocol breaks.
- My own test script failed because the MCP client strips the environment, `docker compose` was not found. Check the harness before blaming the code.

Commands: `docker build`, `docker compose config`, `docker compose run --rm -T`

## Session 47: the remaining wrong picks

What I did:
- The two weak questions from session 45 were not the real problem. New question sets showed `search_issues`, `list_issues` and `search_repositories` pulling questions that belong to other tools (stale issues, unassigned issues, labels, one named repository).
- Round 2 of description wording (7 tools): fresh set 43/54 -> 51/54, reworded 42/48 -> 46/48.
- Round 3 of wording (4 tools) was worse on a set written before it: 23/36 against 29/36 for round 2. I reverted it. Wording had stopped working, each fix moved the error somewhere else.
- The lever that worked was the system prompt in `chat.py`. It said "to list issues call list_issues" and nothing else, which pulled everything there. Three routing lines for old, assigned and labeled issues: confirm set (written before the change) 28/42 -> 39/42, holdout 29/36 -> 35/36, unseen 89% -> 97%, fresh 94% -> 100%.
- `scripts/eval_tool_selection.py` has six sets now. A set that was used to tune is not a fair test any more, so each round gets a new one written before the change.

Still wrong: "who changed X recently" (can go to `search_issues`), "show the newest issues" (1 of 3 on one set). The original and reworded sets were not run again with the new prompt.

One incident: the external hard disk disconnected for a moment during a run (Ollama said the model was not found, Python was not found). The repo and the model were fine after it came back, so I ran everything again.

Learned:
- Always keep the result of the version before a change, otherwise there is nothing to compare to (round 3 would have looked fine without the holdout run of round 2).
- A small model obeys the system prompt more than the tool descriptions. Put routing rules for confusable tools there.
- Six sets cost two hours of CPU time. Write the fair set first, run it once.

Commands: `git checkout -- tools`, `--set holdout`

## Session 48: Phase 5, the MCP client

What I did:
- `mcp_client/` package: `McpClient` (connect, list_tools, call_tool, close, async with), `ServerConfig`, `ToolRegistry`, `ToolInfo`, `ToolResult`, argument validation, timeouts, logging, nine exception classes. `chat.py` now uses it, so there is one client implementation.
- Design: a tool that fails comes back as `ToolResult(is_error=True)` because the model needs the text, only connection, timeout and protocol problems raise.
- Tests: 76 new (units, stdio against a stub server that fails, hangs and crashes, the GitHub server over stdio, in-process with fake GitHub). 1763 pass.
- Docs: `docs/architecture/mcp-client.md` (component, sequence and state diagrams in Mermaid), `docs/api-documentation/mcp-client.md`, README, changelog, Docker image includes the package.

Three things went wrong first and the tests or a real run showed them:
- My first version put `anyio.fail_after` around the SDK connection. The connection outlives the block, so anyio refused ("exit a cancel scope that isn't the current one"). The fix is a background task that owns the connection for its whole life. That also removed the rule that connect and close must run in one task.
- On Python 3.10 `asyncio.TimeoutError` is not `TimeoutError`. My error translation missed `wait_for` timeouts, a test on the 3.10 venv found it.
- A real chat run: the model sent `"limit": "30"`. The server accepts that, my strict schema check refused it and the model gave up. Validation now converts text that looks like a number or a boolean, like the server does.

Learned:
- A long-lived context manager cannot live inside a short cancel scope. Give it its own task.
- A client for a language model must be as forgiving as the server about types, or it makes the model worse.
- Run the real thing once (chat with Ollama) after the unit tests pass, it found the third problem.
- Stdio tests cost 4 seconds each on this disk. Test tool behaviour in-process, keep stdio for what needs a process.

Not done: only the stdio transport exists. A second transport and a manager for several servers are prepared (`transport` field, registry per server) but not built, nothing needs them yet.

Commands: `asyncio.create_task`, `anyio.fail_after`, `asyncio.wait`, `pytest --collect-only`

## Session 49: Phase 6, the local AI engine

What I did:
- `ai_engine/` package: `AiConfig` (environment variables), `OllamaService` (retries, `/api/show` capability check, strict reply parsing), `AiEngine` (the tool loop), typed `AnswerResult` and `ToolExecution`, one error class per model failure. `chat.py` is only the command line now.
- Checked first that `llama3.2:3b` lists the `tools` capability (`/api/tags`), and the engine checks it again before the first question.
- Limits: 5 model requests and 10 tool calls per question, an identical call is not run twice, after the tool budget the model gets no tools and has to answer. Write-verb tools are never offered (all current tools are GET only anyway).
- Tests: `test_ai_engine.py` (fake Ollama and fake MCP client), `test_ai_engine_e2e.py` (real server in-process, fake GitHub and fake Ollama), `test_chat.py` rewritten for the command line. 1825 tests pass.
- Live run with the real model and GitHub: "Show me the 3 oldest open issues of modelcontextprotocol/python-sdk" chose `get_old_issues`, the answer listed the real issues #156, #226, #420 with their ages. 214 s on this CPU, most of it loading the model.

Decisions:
- A tool timeout goes back to the model as the tool message, a lost connection aborts the question.
- Model timeouts are not retried (a CPU model that timed out once will time out again), connection errors and HTTP 5xx are.
- Temperature 0 so the answer follows the tool data.

Learned:
- Tests that fake GitHub replace `httpx.AsyncClient` on the shared `httpx` module, so a fake Ollama client made afterwards got patched too. Keep a reference to the real class from import time.
- A fake MCP client is enough to test the engine, the real server is only needed for the end-to-end tests.

Not done: Docker `ollama` and `chat` services were not run for real, the tool-selection evals were not repeated with temperature 0, there is still only one MCP server and the stdio transport.

## Session 50: Phase 7, the FastAPI backend

What I did:
- `backend/`: routes, schemas, services (chat, GitHub, AI, MCP), SQLAlchemy models and repository (SQLite, async), settings, JSON logging with request ids, one error envelope, CORS. 14 endpoints under `/api/v1`, Swagger at `/docs`.
- `McpService` owns the one MCP connection and starts the server again after it was lost. `AiService` makes one `AiEngine` per question, restored from the stored conversation (new `AiEngine.restore_history`), with a slot limit and a timeout that includes the wait.
- The database is never held open while the model works, the exchange is saved in one transaction at the end, so a failed question leaves nothing behind.
- Tests: 126 new (`test_backend_api.py`, `test_backend_failures.py`, `test_backend_db.py`). I broke the code 12 ways on purpose, 11 were caught at once, the 12th (checking the model again after a failure) needed a new test.
- Live: uvicorn with the real server, real GitHub and `llama3.2:3b`. The chat answered 147 open and 1387 closed issues, the same numbers the counts endpoint gives. 160 s on this CPU.

Learned:
- `asyncio.TimeoutError` is not `TimeoutError` on Python 3.10 (again). The 504 handler missed it until a test used the 3.10 interpreter.
- The fake Ollama service had its own `retries=2`, so a test for a 500 error passed through a silent retry. A test helper that hides a failure makes the test pass for the wrong reason.
- A health check that returns 200 with "down" in the body is invisible to monitors, so a down dependency is 503 with the same envelope.
- A test that put `time.sleep` in a fake handler blocked the whole event loop, so the timeout could not fire. Use `asyncio.sleep` in async handlers.

Not done: no login (run on localhost), no delete or rename of conversations in the API, no streaming of the answer, no Docker service for the backend (only the code is in the image), the React frontend.

## Next

Phase 6 is done. Open ideas: run the tool selection sets again with temperature 0, a streaming answer, try the `ollama` and `chat` Docker services for real (needs disk space for the Ollama image), a manager for several MCP servers and a second transport when something needs them, the two weak model questions (who changed X recently, show the newest issues), then the next phase of the brief (the FastAPI backend will use `mcp_client`).
