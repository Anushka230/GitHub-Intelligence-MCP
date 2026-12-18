# docs/api-documentation/tools.md is generated from the registered tools, it must not fall behind

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent


@pytest.fixture(scope="module")
def generator():
    spec = importlib.util.spec_from_file_location("generate_tool_docs", ROOT / "scripts" / "generate_tool_docs.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_tool_docs_match_the_registered_tools(generator):
    written = (ROOT / "docs" / "api-documentation" / "tools.md").read_text(encoding="utf-8").replace("\r\n", "\n")

    assert written == generator.build(), "run: python scripts/generate_tool_docs.py"


def test_every_tool_is_in_a_group_and_has_a_section(generator):
    text = generator.build()

    for names in generator.GROUPS.values():
        for name in names:
            assert f"### {name}\n" in text


def test_arguments_and_result_types_are_documented(generator):
    text = generator.build()

    assert "| `limit` | number | `10` |" in text
    assert "| `owner` | text | required |" in text
    assert "Returns: list of [IssueRow](#issuerow)" in text
    assert "Returns: [FileContent](#filecontent) or [DirectoryListing](#directorylisting)" in text
    assert "### PullRequestDetails" in text
    assert '"open" / "merged" / "closed"' in text


def test_the_docs_never_contain_a_token_shaped_string(generator):
    import re

    assert not re.search(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_", generator.build())
