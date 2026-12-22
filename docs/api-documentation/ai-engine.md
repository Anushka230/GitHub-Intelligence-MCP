# AI engine API

Package `ai_engine`. Flow diagrams: [../architecture/ai-engine.md](../architecture/ai-engine.md).

```python
import asyncio
from ai_engine import AiConfig, AiEngine, OllamaService
from mcp_client import McpClient, github_server_config

async def main():
    config = AiConfig.from_env()
    async with McpClient(github_server_config()) as client, OllamaService(config) as llm:
        engine = AiEngine(client, llm, config)
        result = await engine.ask("Show me the five oldest open bugs in modelcontextprotocol/python-sdk")
        print(result.answer)
        for step in result.tool_executions:
            print(step.tool, step.arguments, step.status, f"{step.duration_ms:.0f} ms")

asyncio.run(main())
```

## AiConfig

Pydantic model, frozen. `AiConfig.from_env()` reads these variables (empty ones keep the default, a bad value raises `ValueError("Invalid AI engine setting: ...")`).

| Variable | Field | Default | Meaning |
|---|---|---|---|
| `OLLAMA_URL` | `ollama_url` | `http://localhost:11434` | Ollama address. The older `.../api/chat` form is accepted. |
| `OLLAMA_MODEL` | `model` | `llama3.2:3b` | model, must support tools |
| `OLLAMA_TIMEOUT` | `timeout` | `300` | seconds for one model request |
| `OLLAMA_RETRIES` | `retries` | `2` | extra tries after a connection error or HTTP 5xx |
| (none) | `retry_delay` | `1.0` | seconds before the first retry, doubled each time |
| `OLLAMA_TEMPERATURE` | `temperature` | `0` | sampling temperature |
| `OLLAMA_NUM_CTX` | `num_ctx` | model default | context window in tokens |
| `OLLAMA_KEEP_ALIVE` | `keep_alive` | Ollama default | how long the model stays loaded, for example `10m` |
| `AI_MAX_ROUNDS` | `max_rounds` | `5` | model requests per question |
| `AI_MAX_TOOL_CALLS` | `max_tool_calls` | `10` | tool calls per question |
| `AI_MAX_HISTORY` | `max_history_messages` | `40` | messages kept between questions |
| `AI_MAX_TOOL_CHARS` | `max_tool_chars` | `8000` | tool result length shown to the model |
| `AI_LOG_LEVEL` | (chat.py only) | off | `INFO` logs every request and tool call to stderr |

## OllamaService

`OllamaService(config, *, http=None)`, use with `async with`.

| Method | Does |
|---|---|
| `await check_model()` | `POST /api/show`: Ollama is up, the model is installed and lists the `tools` capability |
| `await chat(messages, tools)` | one `POST /api/chat`, no streaming, returns `ModelMessage` (`content`, `tool_calls`, `prompt_tokens`, `completion_tokens`) |
| `await aclose()` | closes the HTTP client if the service created it |

## AiEngine

`AiEngine(client, llm, config=None, *, system_prompt=SYSTEM_PROMPT, allowed_tools=None, on_tool_execution=None)`

| Member | Does |
|---|---|
| `await start(check_model=True)` | checks the model, lists the tools, drops write tools. Returns the tool names. `ask()` calls it when needed. |
| `await ask(question)` | answers one question, returns `AnswerResult`. Raises `AiEngineError` or `McpClientError`, `ValueError` for an empty question. |
| `reset()` | forgets the conversation |
| `history` | copy of the messages |
| `tool_names` | tools offered to the model |

`on_tool_execution` is called with each `ToolExecution` right after it ran, `chat.py` uses it to print `[tool] ...` lines as they happen.

## AnswerResult

| Field | Meaning |
|---|---|
| `question`, `answer`, `model` | |
| `stopped_reason` | `answered`, `max_rounds` or `max_tool_calls` |
| `rounds` | model requests used |
| `tool_executions` | list of `ToolExecution` in order |
| `prompt_tokens`, `completion_tokens` | summed over the rounds |
| `duration_ms` | wall time of the question |
| `tools_used` | tool names, property |

### ToolExecution

`round`, `tool`, `arguments` (after cleaning), `status`, `result_text` (complete), `data` (structured result when the tool has one), `duration_ms`, `ok` (property).

`status` is one of `ok`, `tool_error` (the tool ran and reported a failure, for example GitHub 404), `invalid_arguments`, `unknown_tool`, `malformed`, `duplicate`, `skipped`, `timeout`.

## Errors

All model problems derive from `AiEngineError`:

`OllamaConnectionError`, `OllamaTimeoutError`, `OllamaModelNotFoundError`, `OllamaResponseError`, `ModelToolSupportError`.

MCP connection problems come through unchanged as `McpClientError` subclasses.

## chat.py

`python chat.py "question"` prints the answer, `[tool]` lines for each executed tool and a `[done]` line (model, rounds, tools, time, tokens). Exit code 0 on success, 1 when the model, the server or the settings are broken. Without arguments it starts an interactive session and keeps the conversation.
