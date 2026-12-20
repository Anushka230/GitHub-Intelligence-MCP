# the parts of mcp_client that need no server: config, models, registry, argument validation

import pytest
from mcp import types
from pydantic import BaseModel, ValidationError

from mcp_client import (
    McpAmbiguousToolError,
    McpInvalidArgumentsError,
    McpResponseError,
    McpToolError,
    McpToolNotFoundError,
    ServerConfig,
    ToolInfo,
    ToolRegistry,
    ToolResult,
)
from mcp_client.validation import validate_arguments

SCHEMA = {
    "type": "object",
    "properties": {
        "owner": {"type": "string"},
        "limit": {"type": "integer", "default": 10},
        "state": {"type": "string", "enum": ["open", "closed", "all"]},
    },
    "required": ["owner"],
}


def tool(name="list_things", server="demo", schema=SCHEMA):
    return ToolInfo(server=server, name=name, description="d", input_schema=schema)


def raw_result(text="", structured=None, is_error=False):
    content = [types.TextContent(type="text", text=text)] if text else []
    return types.CallToolResult(content=content, structured_content=structured, is_error=is_error)


# -- config ------------------------------------------------------------------


def test_config_needs_a_name_and_a_command():
    with pytest.raises(ValidationError):
        ServerConfig(name="", command="python")
    with pytest.raises(ValidationError):
        ServerConfig(name="x", command="")


def test_config_rejects_a_timeout_of_zero():
    with pytest.raises(ValidationError):
        ServerConfig(name="x", command="python", connect_timeout=0)


def test_config_does_not_show_the_environment_in_its_repr():
    config = ServerConfig(name="x", command="python", env={"GITHUB_TOKEN": "ghp_SECRET_VALUE"})

    assert "ghp_SECRET_VALUE" not in repr(config)
    assert "ghp_SECRET_VALUE" not in str(config)


def test_config_is_frozen():
    config = ServerConfig(name="x", command="python")

    with pytest.raises(ValidationError):
        config.name = "other"


# -- results -----------------------------------------------------------------


def test_result_unwraps_a_wrapped_value():
    result = ToolResult.from_mcp("s", "t", raw_result("hi", {"result": "hi"}), 1.0)

    assert result.data == "hi"
    assert result.text == "hi"
    assert not result.is_error


def test_result_unwraps_a_wrapped_list():
    result = ToolResult.from_mcp("s", "t", raw_result("[]", {"result": [{"a": 1}]}), 1.0)

    assert result.data == [{"a": 1}]


def test_result_keeps_an_object_that_has_other_keys():
    result = ToolResult.from_mcp("s", "t", raw_result("{}", {"result": 1, "other": 2}), 1.0)

    assert result.data == {"result": 1, "other": 2}


def test_result_reads_json_text_when_there_is_no_structured_content():
    result = ToolResult.from_mcp("s", "t", raw_result('{"a": 1}'), 1.0)

    assert result.data == {"a": 1}


def test_result_data_is_none_for_plain_text():
    result = ToolResult.from_mcp("s", "t", raw_result("just words"), 1.0)

    assert result.data is None
    assert result.text == "just words"


def test_error_result_drops_the_server_prefix():
    result = ToolResult.from_mcp("s", "get_x", raw_result("Error executing tool get_x: not found", is_error=True), 1.0)

    assert result.is_error
    assert result.text == "not found"
    assert result.data is None


def test_raise_for_error_raises_for_a_failed_tool_and_returns_self_otherwise():
    failed = ToolResult.from_mcp("s", "get_x", raw_result("bad", is_error=True), 1.0)
    fine = ToolResult.from_mcp("s", "get_x", raw_result("ok", {"result": "ok"}), 1.0)

    with pytest.raises(McpToolError, match="bad"):
        failed.raise_for_error()
    assert fine.raise_for_error() is fine


class Row(BaseModel):
    name: str
    size: int


def test_parse_turns_data_into_models():
    result = ToolResult.from_mcp("s", "t", raw_result("x", {"result": [{"name": "a", "size": 1}]}), 1.0)

    assert result.parse(list[Row]) == [Row(name="a", size=1)]


def test_parse_reports_data_of_the_wrong_shape():
    result = ToolResult.from_mcp("s", "t", raw_result("x", {"result": [{"name": "a"}]}), 1.0)

    with pytest.raises(McpResponseError, match="does not match"):
        result.parse(list[Row])


def test_parse_of_a_failed_result_raises_the_tool_error():
    result = ToolResult.from_mcp("s", "get_x", raw_result("bad", is_error=True), 1.0)

    with pytest.raises(McpToolError):
        result.parse(Row)


def test_tool_info_is_built_from_the_sdk_tool():
    sdk_tool = types.Tool(name="a", description=None, input_schema={"type": "object"}, output_schema=None)

    info = ToolInfo.from_mcp("demo", sdk_tool)

    assert (info.server, info.name, info.description) == ("demo", "a", "")
    assert info.output_schema is None


# -- registry ----------------------------------------------------------------


def test_registry_finds_a_tool_by_name():
    registry = ToolRegistry()
    registry.replace_server("demo", [tool("a"), tool("b")])

    assert registry.get("a").name == "a"
    assert "b" in registry
    assert registry.names() == ["a", "b"]
    assert len(registry) == 2


def test_registry_unknown_tool_raises():
    registry = ToolRegistry()
    registry.replace_server("demo", [tool("a")])

    with pytest.raises(McpToolNotFoundError, match="nope"):
        registry.get("nope")
    with pytest.raises(McpToolNotFoundError):
        registry.get("a", server="other")


def test_registry_replace_forgets_old_tools_of_that_server_only():
    registry = ToolRegistry()
    registry.replace_server("one", [tool("a", "one"), tool("b", "one")])
    registry.replace_server("two", [tool("c", "two")])

    registry.replace_server("one", [tool("a", "one")])

    assert registry.names() == ["a", "c"]
    assert registry.names("one") == ["a"]


def test_registry_same_name_on_two_servers_must_name_the_server():
    registry = ToolRegistry()
    registry.replace_server("one", [tool("search", "one")])
    registry.replace_server("two", [tool("search", "two")])

    with pytest.raises(McpAmbiguousToolError, match="one, two"):
        registry.get("search")
    assert registry.get("search", server="two").server == "two"


def test_registry_remove_server():
    registry = ToolRegistry()
    registry.replace_server("one", [tool("a", "one")])

    registry.remove_server("one")

    assert len(registry) == 0
    assert list(registry) == []


# -- argument validation -----------------------------------------------------


def test_valid_arguments_pass_and_are_returned_as_a_dict():
    assert validate_arguments(tool(), {"owner": "python", "limit": 5}) == {"owner": "python", "limit": 5}


def test_none_arguments_count_as_empty():
    with pytest.raises(McpInvalidArgumentsError, match="owner"):
        validate_arguments(tool(), None)
    assert validate_arguments(tool(schema={"type": "object"}), None) == {}


def test_missing_required_argument_is_named():
    with pytest.raises(McpInvalidArgumentsError) as caught:
        validate_arguments(tool(), {"limit": 3})

    assert caught.value.tool == "list_things"
    assert any("owner" in problem for problem in caught.value.problems)


def test_wrong_type_names_the_argument():
    with pytest.raises(McpInvalidArgumentsError) as caught:
        validate_arguments(tool(), {"owner": "python", "limit": "ten"})

    assert caught.value.problems == ["limit: 'ten' is not of type 'integer'"]


def test_value_outside_the_enum_is_refused():
    with pytest.raises(McpInvalidArgumentsError, match="state"):
        validate_arguments(tool(), {"owner": "python", "state": "weird"})


def test_every_mistake_is_listed_not_only_the_first():
    with pytest.raises(McpInvalidArgumentsError) as caught:
        validate_arguments(tool(), {"limit": "x", "state": "weird"})

    assert len(caught.value.problems) == 3


# -- numbers and booleans sent as text -----------------------------------------

LOOSE = {
    "type": "object",
    "properties": {
        "limit": {"type": "integer"},
        "ratio": {"type": "number"},
        "flag": {"type": "boolean"},
        "ref": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "count": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
        "name": {"type": "string"},
    },
}


@pytest.mark.parametrize("sent, expected", [
    ({"limit": "30"}, {"limit": 30}),
    ({"limit": " 7 "}, {"limit": 7}),
    ({"limit": "-2"}, {"limit": -2}),
    ({"ratio": "0.5"}, {"ratio": 0.5}),
    ({"flag": "true"}, {"flag": True}),
    ({"flag": "False"}, {"flag": False}),
    ({"count": "4"}, {"count": 4}),
    ({"limit": 30.0}, {"limit": 30.0}),
])
def test_text_that_looks_like_the_wanted_type_is_converted(sent, expected):
    assert validate_arguments(tool(schema=LOOSE), sent) == expected


def test_a_string_stays_a_string_when_a_string_is_allowed():
    assert validate_arguments(tool(schema=LOOSE), {"name": "30", "ref": "123"}) == {"name": "30", "ref": "123"}


@pytest.mark.parametrize("sent", [{"limit": "ten"}, {"limit": "3.5"}, {"flag": "yes"}, {"ratio": "abc"}, {"count": "x"}])
def test_text_that_cannot_be_converted_is_still_refused(sent):
    with pytest.raises(McpInvalidArgumentsError):
        validate_arguments(tool(schema=LOOSE), sent)


def test_a_boolean_is_not_accepted_as_a_number():
    with pytest.raises(McpInvalidArgumentsError):
        validate_arguments(tool(schema=LOOSE), {"limit": True})

