"""AI provider interfaces. Business logic depends on these, never on a vendor."""

from __future__ import annotations

from typing import Any, Protocol


class AIUnavailableError(Exception):
    """The AI service cannot be used right now (down, model not loaded, blocked host).
    The message is safe to show to the user."""


class AIResponseError(Exception):
    """The model answered, but not in the expected format."""


class EmbeddingProvider(Protocol):
    model: str

    def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        """L2-normalized vectors. `query=True` applies the model's query instruction."""
        ...


class LLMProvider(Protocol):
    chat_model: str

    def chat_json(
        self,
        messages: list[dict[str, str]],
        schema: dict[str, Any],
        schema_name: str,
        max_tokens: int = 800,
    ) -> dict[str, Any]:
        """Structured answer validated as JSON. No tools, no side effects."""
        ...
