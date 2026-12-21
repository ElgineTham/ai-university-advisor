"""Fixtures for tests/agent. Keep every test independent of the real .env and key."""
import pytest


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ADVISOR_LLM_MODEL", raising=False)
    monkeypatch.delenv("ADVISOR_KB_DB", raising=False)
