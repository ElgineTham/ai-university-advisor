"""Tests for specs/math-chem-bio.md (real data and the rest of the app). No network, key or live
model (tests/conftest.py)."""
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parents[1]
for _d in ("math_chem_bio", "econ_physics", "orchestrator", "agent", "chat", "tools", "corpus",
           "major_rules", "hcde_data", "starting_course", "major_choice", "own_courses"):
    _p = str(TESTS / _d)
    if _p not in sys.path:
        sys.path.append(_p)

pytest.register_assert_rewrite("ep_helpers", "mcb_helpers")


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "ADVISOR_KB_DB", "ADVISOR_CATALOG", "ADVISOR_LLM_MODEL",
                 "ADVISOR_ORCHESTRATOR_MODEL", "ADVISOR_AGENT_MODEL"):
        monkeypatch.delenv(name, raising=False)
