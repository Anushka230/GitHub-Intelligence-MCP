"""Talking to the chat endpoint of Ollama."""

import os
from collections.abc import Mapping
from urllib.parse import urlparse

import httpx

DEFAULT_URL = "http://localhost:11434/api/chat"
DEFAULT_MODEL = "llama3.2:3b"


def settings_from_environment(environ: Mapping[str, str]) -> tuple[str, str]:
    """The Ollama URL and model. Docker Compose sets both to reach the ollama service."""
    return environ.get("OLLAMA_URL", DEFAULT_URL), environ.get("OLLAMA_MODEL", DEFAULT_MODEL)


OLLAMA_URL, MODEL = settings_from_environment(os.environ)


class OllamaError(Exception):
    pass


async def ask_ollama(http, messages, tools):
    try:
        response = await http.post(
            OLLAMA_URL,
            json={"model": MODEL, "messages": messages, "tools": tools, "stream": False},
        )
    except httpx.ConnectError:
        raise OllamaError(f"Can't reach Ollama at {urlparse(OLLAMA_URL).netloc}. Is it running?")
    except httpx.TimeoutException:
        raise OllamaError("Ollama took too long to answer. A small CPU-only model can be slow, try again.")

    if response.status_code >= 400:
        raise OllamaError(error_text(response))
    return response.json()["message"]


def error_text(response):
    # Ollama sends {"error": "..."} when something is wrong
    try:
        detail = response.json()["error"]
    except (ValueError, KeyError, TypeError):
        detail = f"HTTP {response.status_code}"
    text = f"Ollama returned an error: {detail}"
    if response.status_code == 404:
        text += f"\nIf the model is not installed, run: ollama pull {MODEL}"
    return text
