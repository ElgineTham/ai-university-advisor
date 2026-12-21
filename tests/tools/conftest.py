"""Fixtures for tests/tools. Keep every test independent of the real key and db path."""
import pytest


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ADVISOR_KB_DB", raising=False)


@pytest.fixture(scope="session")
def tb():
    from advisor.tools import Toolbox
    return Toolbox()


@pytest.fixture(scope="session")
def client():
    from tools_helpers import api_client
    return api_client()
