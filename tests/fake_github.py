# helpers shared by the offline GitHub tests

import asyncio

import httpx

import github_client

REAL_ASYNC_CLIENT = httpx.AsyncClient


def use_fake_github(monkeypatch, handler):
    # every AsyncClient github_client creates will talk to `handler` instead of the internet
    def fake_client(**kwargs):
        return REAL_ASYNC_CLIENT(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(github_client.httpx, "AsyncClient", fake_client)


def run(coro):
    return asyncio.run(coro)


def reply_with(items):
    return lambda request: httpx.Response(200, json=items)


def serve_pages(monkeypatch, pages):
    # returns the list of page numbers that were requested
    asked = []

    def handler(request):
        page = int(request.url.params.get("page", "1"))
        asked.append(page)
        items = pages[page - 1] if page <= len(pages) else []
        return httpx.Response(200, json=items)

    use_fake_github(monkeypatch, handler)
    return asked
