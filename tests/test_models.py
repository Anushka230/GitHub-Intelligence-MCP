# the result models: every tool is typed, the typing is enforced, and bad data is reported

import asyncio
import json
import typing

import httpx
import pytest
from mcp import Client
from pydantic import BaseModel, ValidationError

import github_client
import models
import server
import tools
from fake_github import reply_with, run, use_fake_github
from test_all_tools import TOOLS

CLIENT_TOOLS = list(TOOLS)


def registered_tools():
    async def go():
        async with Client(server.mcp) as client:
            return (await client.list_tools()).tools

    return {tool.name: tool for tool in asyncio.run(go())}


def model_classes_in(annotation):
    # list[IssueRow] -> [IssueRow], FileContent | DirectoryListing -> both
    found = []
    for part in (annotation, *typing.get_args(annotation)):
        if isinstance(part, type) and issubclass(part, BaseModel):
            found.append(part)
    return found


@pytest.mark.parametrize("name", CLIENT_TOOLS)
def test_every_client_tool_is_checked_against_a_model(name):
    function = getattr(github_client, name)

    assert hasattr(function, "__wrapped__"), f"{name} is missing the @_typed decorator"
    returned = typing.get_type_hints(function)["return"]
    classes = model_classes_in(returned)
    assert classes, f"{name} does not return a model from models.py"
    assert all(cls.__module__ == "models" for cls in classes)


@pytest.mark.parametrize("name", CLIENT_TOOLS)
def test_every_server_tool_publishes_a_schema_made_from_a_model(name):
    tool = registered_tools()[name]
    schema = json.dumps(tool.output_schema)

    assert tool.output_schema, f"{name} has no output schema"
    # a plain dict would show up as an object that accepts anything
    assert '"additionalProperties": true' not in schema
    assert '"additionalProperties": false' in schema


@pytest.mark.parametrize("name", CLIENT_TOOLS)
def test_server_and_client_use_the_same_model_for_each_tool(name):
    client_models = model_classes_in(typing.get_type_hints(getattr(github_client, name))["return"])
    server_models = model_classes_in(typing.get_type_hints(tools.ALL_TOOLS.get(name) or getattr(server, name))["return"])

    assert client_models == server_models


def test_a_model_rejects_a_field_it_does_not_know():
    with pytest.raises(ValidationError):
        models.CodeHit(path="a", name="a", url="u", extra="no")


def test_a_model_rejects_a_missing_field():
    with pytest.raises(ValidationError):
        models.CodeHit(path="a", name="a")


def test_a_model_accepts_none_where_the_field_allows_it():
    row = models.BranchRow(name="main", protected=False, sha="abc1234")
    assert row.sha == "abc1234"
    hit = models.CommitRow(sha="a", message="m", author_name="n", author_login=None, date="d", url="u")
    assert hit.author_login is None


def test_pull_request_state_must_be_one_of_the_three_words():
    base = dict(number=1, title="t", draft=False, author=None, head="h", base="b", labels=[],
                created_at="c", updated_at="u", closed_at=None, merged_at=None, url="x")
    models.PullRequestRow(state="merged", **base)
    with pytest.raises(ValidationError):
        models.PullRequestRow(state="weird", **base)


def test_results_are_model_instances_and_plain_data_comes_from_model_dump(monkeypatch):
    use_fake_github(monkeypatch, reply_with([{"name": "main", "protected": True, "commit": {"sha": "abcdef123456"}}]))

    result = asyncio.run(github_client.get_branches("octo", "demo"))

    assert isinstance(result[0], models.BranchRow)
    assert result[0].model_dump() == {"name": "main", "protected": True, "sha": "abcdef1"}


def test_data_that_does_not_fit_the_model_is_reported_as_a_github_error(monkeypatch):
    # a function that builds a row with a wrong type, the way a changed GitHub answer could
    @github_client._typed
    async def broken() -> list[models.BranchRow]:
        return [{"name": "main", "protected": "maybe", "sha": "abc1234"}]

    with pytest.raises(github_client.GitHubError, match="form this tool does not know"):
        asyncio.run(broken())


def test_the_typed_wrapper_does_not_hide_other_errors(monkeypatch):
    use_fake_github(monkeypatch, lambda request: httpx.Response(404, json={}))

    with pytest.raises(github_client.GitHubNotFound):
        run(github_client.get_branches("octo", "gone"))
