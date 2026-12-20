"""Check tool arguments against the input schema before anything is sent."""

import re
from collections.abc import Mapping
from typing import Any

from jsonschema import Draft202012Validator

from mcp_client.errors import McpInvalidArgumentsError
from mcp_client.models import ToolInfo

_INTEGER_TEXT = re.compile(r"^[+-]?\d+$")
_NOT_CONVERTIBLE = object()


def _has_type(value: Any, kind: str | None) -> bool:
    if kind == "string":
        return isinstance(value, str)
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "null":
        return value is None
    if kind == "array":
        return isinstance(value, list)
    if kind == "object":
        return isinstance(value, dict)
    return False


def _from_text(text: str, kind: str | None) -> Any:
    text = text.strip()
    if kind == "integer" and _INTEGER_TEXT.match(text):
        return int(text)
    if kind == "number":
        try:
            return float(text)
        except ValueError:
            return _NOT_CONVERTIBLE
    if kind == "boolean" and text.lower() in ("true", "false"):
        return text.lower() == "true"
    return _NOT_CONVERTIBLE


def _coerce(value: Any, schema: Mapping[str, Any]) -> Any:
    """Turn "30" into 30 and "true" into True when the schema asks for a number or a boolean.

    Language models often send numbers as text, and the MCP server accepts that. A value that
    already has an allowed type, or cannot be converted, is returned unchanged for the validator.
    """
    kinds = [option.get("type") for option in schema.get("anyOf", [schema])]
    if not isinstance(value, str) or any(_has_type(value, kind) for kind in kinds):
        return value
    for kind in kinds:
        converted = _from_text(value, kind)
        if converted is not _NOT_CONVERTIBLE:
            return converted
    return value


def validate_arguments(tool: ToolInfo, arguments: Mapping[str, Any] | None) -> dict[str, Any]:
    """Return the arguments as a dict (numbers and booleans sent as text are converted), or raise
    McpInvalidArgumentsError.

    The server checks again and has its own, stricter rules (for example that an owner is a plain
    name). This only catches what the schema can say: missing arguments, wrong types, values
    outside the allowed ones.
    """
    properties = tool.input_schema.get("properties", {})
    args = {key: _coerce(value, properties[key]) if key in properties else value for key, value in dict(arguments or {}).items()}
    validator = Draft202012Validator(tool.input_schema)
    problems = [
        f"{'.'.join(str(part) for part in error.path) or 'arguments'}: {error.message}"
        for error in sorted(validator.iter_errors(args), key=lambda e: list(map(str, e.path)))
    ]
    if problems:
        raise McpInvalidArgumentsError(tool.name, problems)
    return args
