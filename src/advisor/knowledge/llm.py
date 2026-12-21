"""Anthropic LLM wrapper."""

from __future__ import annotations

import os

from .errors import LLMError, LLMNotConfigured

DEFAULT_MODEL = "claude-sonnet-5-5"


class AnthropicLLM:
    def __init__(self, model: str | None = None, max_tokens: int = 1024, client=None):
        self._model = model or os.environ.get("ADVISOR_LLM_MODEL") or DEFAULT_MODEL
        self._max_tokens = max_tokens
        if client is None:
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise LLMNotConfigured("ANTHROPIC_API_KEY is not set")
            import anthropic

            client = anthropic.Anthropic()
        self._client = client

    @property
    def model(self) -> str:
        return self._model

    def __call__(self, system: str, user: str) -> str:
        try:
            resp = self._client.messages.create(
                model=self._model,
                max_tokens=self._max_tokens,
                temperature=0,
                system=system,
                messages=[{"role": "user", "content": user}],
            )
            return "".join(
                b.text for b in resp.content if getattr(b, "type", None) == "text"
            )
        except Exception as e:
            raise LLMError(f"LLM call failed: {e}") from e
