"""Tests for specs/major-choice.md. No network, key or model (tests/conftest.py)."""
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parents[1]
for _d in ("orchestrator", "agent", "chat", "tools", "corpus", "major_rules", "hcde_data",
           "starting_course", "major_choice"):
    _p = str(TESTS / _d)
    if _p not in sys.path:
        sys.path.append(_p)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "ADVISOR_KB_DB", "ADVISOR_CATALOG", "ADVISOR_LLM_MODEL",
                 "ADVISOR_ORCHESTRATOR_MODEL", "ADVISOR_AGENT_MODEL"):
        monkeypatch.delenv(name, raising=False)
