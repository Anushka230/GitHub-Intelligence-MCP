"""Errors of the AI engine. The messages are written for the person using the program."""


class AiEngineError(Exception):
    """Base class, catch this to handle every problem with the model."""


class OllamaConnectionError(AiEngineError):
    """Ollama is not running or not reachable."""


class OllamaTimeoutError(AiEngineError):
    """Ollama did not answer in time."""


class OllamaModelNotFoundError(AiEngineError):
    """The configured model is not installed in Ollama."""


class OllamaResponseError(AiEngineError):
    """Ollama answered with an error, or with something that is not a valid chat reply."""


class ModelToolSupportError(AiEngineError):
    """The configured model cannot call tools."""
