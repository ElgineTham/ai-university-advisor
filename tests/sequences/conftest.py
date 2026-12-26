"""Tests of the rule of specs/math-chem-bio.md, sections 1 to 3 (AC-1 to AC-15), on small made-up
catalogs. No network, key or model (tests/conftest.py)."""
import sys
from pathlib import Path

import pytest

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "ADVISOR_KB_DB", "ADVISOR_CATALOG", "ADVISOR_LLM_MODEL",
                 "ADVISOR_ORCHESTRATOR_MODEL", "ADVISOR_AGENT_MODEL"):
        monkeypatch.delenv(name, raising=False)
