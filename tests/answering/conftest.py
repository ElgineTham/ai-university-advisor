"""Fixtures for tests/answering. Keep every test independent of the real .env and key."""
import pytest


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    """No test may see (or leak) a real key, model override or db path."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ADVISOR_LLM_MODEL", raising=False)
    monkeypatch.delenv("ADVISOR_KB_DB", raising=False)
