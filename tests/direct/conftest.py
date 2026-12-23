import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1]
for _d in ("orchestrator", "agent", "chat", "tools"):
    _p = str(TESTS / _d)
    if _p not in sys.path:
        sys.path.append(_p)
