"""Round 3: default answerer wiring (spec: specs/rag-backend.md, AC-21, API default answerer).

The default answerer builds HybridRetriever(store) with defaults top_n=6, k_each=20, degree="cs".
"""
import re

import pytest
from fastapi.testclient import TestClient

from advisor.api import create_app

from answering_helpers import mk, patch_everywhere, write_catalog


class RecKB:
    instances = []
    chunks = []
    all_calls = []
    sem_calls = []

    def __init__(self, *args, **kw):
        RecKB.instances.append(self)

    def count(self):
        return len(RecKB.chunks)

    def _visible(self, degree):
        return [c for c in RecKB.chunks
                if degree is None or degree in c.degrees or "all" in c.degrees]

    def all_chunks(self, degree=None):
        RecKB.all_calls.append(degree)
        return self._visible(degree)

    def semantic_search(self, query, k, degree=None):
        RecKB.sem_calls.append((query, k, degree))
        ids = [c.id for c in self._visible(degree)]
        return [(i, 1.0 - 0.01 * n) for n, i in enumerate(ids[:k])]


class RecClaude:
    calls = []

    def __init__(self, *args, **kw):
        pass

    def __call__(self, system, user):
        RecClaude.calls.append((system, user))
        return "Widgets are common [1]."


@pytest.fixture
def env(tmp_path, monkeypatch):
    RecKB.instances, RecKB.chunks, RecKB.all_calls, RecKB.sem_calls = [], [], [], []
    RecClaude.calls = []
    db = tmp_path / "db"
    db.mkdir()
    monkeypatch.setenv("ADVISOR_KB_DB", str(db))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-key-not-real")
    patch_everywhere(monkeypatch, "ChunkStore", RecKB)
    patch_everywhere(monkeypatch, "AnthropicLLM", RecClaude)
    return tmp_path


def test_ac21_default_answerer_uses_top_n_6_k_each_20_and_degree_cs(env):
    RecKB.chunks = [mk(f"w-{i:02d}", text=f"common widget {i}", title=f"Widget {i}",
                       degrees=("cs",)) for i in range(12)]
    cat = write_catalog(env)
    r = TestClient(create_app(cat)).post("/ask", json={"question": "common widget"})
    assert r.status_code == 200, r.text
    (system, user), = RecClaude.calls
    nums = re.findall(r"^\[(\d+)\] ", user, re.M)
    assert nums == ["1", "2", "3", "4", "5", "6"]
    assert "[7]" not in user
    assert len(r.json()["retrieved"]) == 6
    assert RecKB.sem_calls, "semantic_search was never called"
    assert {k for _, k, _ in RecKB.sem_calls} == {20}
    assert {d for _, _, d in RecKB.sem_calls} == {"cs"}
    assert RecKB.all_calls and set(RecKB.all_calls) == {"cs"}
