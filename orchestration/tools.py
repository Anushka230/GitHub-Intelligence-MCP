"""Tool descriptions in the shape Ollama wants, and clean-up of what the model sends back."""


def to_ollama_tools(mcp_tools):
    # Ollama wants the same info the MCP server gives us, just wrapped differently.
    # mcp_tools: anything with name, description and input_schema (ToolInfo)
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description or "",
                "parameters": tool.input_schema,
            },
        }
        for tool in mcp_tools
    ]


def clean_args(args, schema):
    # the 3B model likes to add made-up arguments (stars=None etc.),
    # keep only the ones the tool really has and drop empty values
    allowed = schema.get("properties", {})
    return {k: v for k, v in args.items() if k in allowed and v is not None}
