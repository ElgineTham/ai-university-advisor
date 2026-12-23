import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parents[1]
for _d in ("orchestrator", "agent", "chat", "plan_facts"):
    _p = str(TESTS / _d)
    if _p not in sys.path:
        sys.path.append(_p)


@pytest.fixture(scope="session")
def tb():
    from advisor.tools import Toolbox
    return Toolbox()
