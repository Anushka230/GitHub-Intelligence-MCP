# fakes shared by the tests of the orchestration module, the command line chat and the API:
# a tool description, a fake MCP client and the replies of a fake Ollama

from types import SimpleNamespace

import orchestration

REPO_SCHEMA = {
    "type": "object",
    "properties": {"owner": {"type": "string"}, "repo": {"type": "string"}, "limit": {"type": "integer"}},
    "required": ["owner", "repo"],
}


def make_tool(name="get_repo_summary", description="Gets a repo.", schema=REPO_SCHEMA):
    return SimpleNamespace(name=name, description=description, input_schema=schema)


def ollama_tools(*names):
    return orchestration.to_ollama_tools([make_tool(n) for n in names])


class FakeMCP:
    # stands in for the MCP client, remembers every call it gets
    def __init__(self, texts=None, is_error=False, raises=None):
        self.texts = ["tool result"] if texts is None else texts
        self.is_error = is_error
        self.raises = raises
        self.calls = []

    async def call_tool(self, name, args):
        self.calls.append((name, args))
        if self.raises is not None:
            raise self.raises
        return SimpleNamespace(text="\n".join(self.texts), is_error=self.is_error)


def text_reply(text):
    return {"message": {"role": "assistant", "content": text}}


def tool_reply(*calls):
    return {
        "message": {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"function": {"name": n, "arguments": a}} for n, a in calls],
        }
    }


def tool_call_reply(name="get_repo_summary", args=None):
    call = {"function": {"name": name, "arguments": args or {}}}
    return {"message": {"role": "assistant", "content": "", "tool_calls": [call]}}
