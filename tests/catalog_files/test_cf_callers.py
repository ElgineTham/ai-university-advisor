"""The four callers: AC-3, AC-4, AC-6 (caller part), AC-8 (lookups)."""
import importlib
import inspect
import json
import os
import subprocess

import pytest
from fastapi.testclient import TestClient

from advisor.api import create_app
from advisor.knowledge import KnowledgeError
from advisor.knowledge.ingest import build_index
from advisor.planner import CatalogError, load_catalog, make_plan
from advisor.tools import Toolbox
from cf_helpers import (COURSES, DEGREE_PARTS, dump, empty_inputs, four_callers, ingest,
                        make_split, single_data)
from real_catalog import REAL_PATH, ROOT, cs_course_ids, real_data
from test_cf_read_catalog import ERRORS, broken_tree

MANIFEST = ROOT / "data" / "knowledge" / "chunks.jsonl"
PY = ROOT / ".venv" / "bin" / "python"


# ---------------------------------------------------------------- signatures

@pytest.mark.parametrize("fn, params", [
    (load_catalog, ["path"]),
    (create_app, ["catalog_path", "answerer", "streamer"]),
    (Toolbox, ["catalog_path", "descriptions_path", "retriever"]),
    (build_index, ["catalog_path", "descriptions_path", "sources_dir", "db_path",
                   "manifest_path", "embed", "embedder_name"]),
])
def test_contract_caller_signatures_are_unchanged(fn, params):
    assert list(inspect.signature(fn).parameters) == params


# ---------------------------------------------------------------- AC-4 (and split files)

def test_ac4_single_file_and_split_files_give_the_same_in_all_four_callers(tmp_path):
    single = dump(tmp_path / "single.json", single_data())
    split = make_split(tmp_path / "tree")
    a = four_callers(single, tmp_path, "single")
    b = four_callers(split, tmp_path, "split")
    assert a["planner"] == b["planner"]
    assert a["api"] == b["api"]
    assert a["toolbox"] == b["toolbox"]
    assert a["ingest"] == b["ingest"]

    # Exact values, so that "both equally wrong" cannot pass.
    name, unlocks, plan = a["planner"]
    assert name == "Split Degree"
    assert unlocks["MATH 124"] == ["CHEM E 476", "E E 215"]
    assert unlocks["CSE 142"] == ["CSE 143"]
    planned = [c for q in plan["quarters"] for c in q["courses"]]
    assert sorted(planned) == ["CHEM E 476", "CSE 142", "CSE 143", "E E 215", "MATH 124"]
    assert a["api"][0]["course_count"] == len(COURSES)
    # The index leaves out PHIL 120, which the degree doesn't use (specs/hcde-data.md section 5).
    assert a["ingest"][0] == len(COURSES) - 1


def test_ac4_env_catalog_accepts_single_and_degree_files(tmp_path, monkeypatch):
    import advisor.api as api

    single = dump(tmp_path / "single.json", single_data())
    split = make_split(tmp_path / "tree")
    try:
        for path in (single, split):
            monkeypatch.setenv("ADVISOR_CATALOG", str(path))
            api = importlib.reload(api)
            got = TestClient(api.app).get("/health")
            assert got.status_code == 200
            assert got.json()["course_count"] == len(COURSES)
    finally:
        monkeypatch.undo()
        importlib.reload(api)


# ---------------------------------------------------------------- AC-8

def test_ac8_unmentioned_course_can_be_looked_up(tmp_path):
    split = make_split(tmp_path / "tree")
    desc, _ = empty_inputs(tmp_path)
    res = Toolbox(catalog_path=split, descriptions_path=desc).run("get_course",
                                                                  {"course_id": "PHIL 120"})
    assert res.ok is True, res.content
    assert "Logic" in json.dumps(res.content)
    got = TestClient(create_app(split)).get("/courses/PHIL 120")
    assert got.status_code == 200
    assert "Logic" in got.text
    _, manifest, _ = ingest(split, tmp_path)
    ids = [json.loads(line)["id"] for line in manifest.read_text(encoding="utf-8").splitlines()]
    # It can be looked up, but the search index has only what the degree uses
    # (specs/hcde-data.md section 5).
    assert "phil-120-card" not in ids
    assert "cse-142-card" in ids


# ---------------------------------------------------------------- AC-3: default paths

@pytest.fixture
def elsewhere(tmp_path, monkeypatch):
    """A working directory outside the project, holding a decoy data/degrees/cs.json."""
    dump(tmp_path / "data" / "degrees" / "cs.json", single_data())
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_ac3_load_catalog_on_the_default_degree_file(elsewhere):
    cat = load_catalog(REAL_PATH)
    data = real_data()
    assert cat.degree_name == data["degree"]["name"]
    for cid in data["courses"]:
        assert cat.unlocks(cid) == sorted(
            c for c, v in data["courses"].items() if any(cid in g for g in v["prereqs"])), cid
    make_plan(cat, "AU2026", "SP2030", max_credits=18)


def test_ac3_toolbox_default_from_another_directory(elsewhere):
    data = real_data()
    single = dump(elsewhere / "merged.json", data)
    default, merged = Toolbox(), Toolbox(catalog_path=single)
    for cid in data["courses"]:
        for name in ("get_course", "get_unlocks"):
            res = default.run(name, {"course_id": cid})
            assert res.ok is True, (cid, res.content)
            got = dict(res.content)
            # specs/econ-physics.md: the default toolbox also loads Economics, so it names that
            # major; the one-file toolbox only has the id in capitals.
            if "majors_note" in got:
                got["majors_note"] = got["majors_note"].replace("admitted to Economics",
                                                                "admitted to ECON")
            assert got == merged.run(name, {"course_id": cid}).content, (name, cid)


def test_ac3_app_default_from_another_directory(elsewhere, monkeypatch):
    import advisor.api as api

    monkeypatch.delenv("ADVISOR_CATALOG", raising=False)
    data = real_data()
    try:
        api = importlib.reload(api)
        client = TestClient(api.app)
        assert len(cs_course_ids(data)) == 103  # HCDE's courses come on top
        assert client.get("/health").json()["course_count"] == len(data["courses"])
        for cid, course in data["courses"].items():
            got = client.get(f"/courses/{cid}")
            assert got.status_code == 200, cid
            assert course["title"] in got.json().values(), cid
    finally:
        monkeypatch.undo()
        importlib.reload(api)


# Runs the ingest CLI with no --catalog, a fake embedder in place of the default one, and no network.
CLI_WRAPPER = """
import runpy, socket, sys
def refuse(*a, **k):
    raise ConnectionRefusedError("network is blocked in tests")
socket.socket.connect = refuse
import advisor.knowledge as kn
import advisor.knowledge.store as store
Real = store.ChunkStore
def fake(texts):
    return [[1.0, float(len(t) % 7) + 1.0, float(len(t) % 11) + 1.0] for t in texts]
def wrapper(path, *a, **k):
    print("FAKE-STORE", file=sys.stderr)
    return Real(path, embed=fake, embedder_name="fake-cli")
store.ChunkStore = wrapper
kn.ChunkStore = wrapper
sys.argv = ["ingest"] + sys.argv[1:]
runpy.run_module("advisor.knowledge.ingest", run_name="__main__")
"""


def test_ac3_ingest_cli_default_catalog_from_another_directory(elsewhere):
    script = elsewhere / "run_ingest.py"
    script.write_text(CLI_WRAPPER, encoding="utf-8")
    manifest = elsewhere / "chunks.jsonl"
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(ROOT / "src"))
    r = subprocess.run([str(PY), str(script), "--db", str(elsewhere / "db"),
                        "--manifest", str(manifest)],
                       capture_output=True, text=True, cwd=elsewhere, env=env, timeout=120)
    assert r.returncode == 0, r.stderr
    assert "FAKE-STORE" in r.stderr
    assert manifest.read_bytes() == MANIFEST.read_bytes()


# ---------------------------------------------------------------- AC-6: caller error types

@pytest.mark.parametrize("case", list(ERRORS))
def test_ac6_load_catalog_create_app_and_toolbox(tmp_path, case):
    path, names = broken_tree(tmp_path / "tree", case)
    desc, _ = empty_inputs(tmp_path)
    for call in (lambda: load_catalog(path), lambda: create_app(path),
                 lambda: Toolbox(catalog_path=path, descriptions_path=desc)):
        with pytest.raises(CatalogError) as ei:
            call()
        message = str(ei.value).replace(str((tmp_path / "tree").resolve()), "")
        message = message.replace(str(tmp_path / "tree"), "")
        assert any(n in message for n in names), (names, str(ei.value))


@pytest.mark.parametrize("case", list(ERRORS))
def test_ac6_ingest_raises_knowledge_error_and_writes_nothing(tmp_path, case):
    path, names = broken_tree(tmp_path / "tree", case)
    with pytest.raises(KnowledgeError) as ei:
        ingest(path, tmp_path)
    message = str(ei.value).replace(str((tmp_path / "tree").resolve()), "")
    message = message.replace(str(tmp_path / "tree"), "")
    assert any(n in message for n in names), (names, str(ei.value))
    assert not (tmp_path / "out-run").exists()


def test_ac6_failed_ingest_leaves_the_previous_index_alone(tmp_path):
    from advisor.knowledge.store import ChunkStore
    from cf_helpers import fake_embed

    path = make_split(tmp_path / "tree")
    _, manifest, db = ingest(path, tmp_path)
    before = manifest.read_bytes()
    (tmp_path / "tree" / "courses" / "cse.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(KnowledgeError):
        ingest(path, tmp_path)
    assert manifest.read_bytes() == before
    store = ChunkStore(db, embed=fake_embed, embedder_name="fake-cf")
    assert store.get("cse-142-card") is not None


def test_ac6_ingest_cli_bad_course_file_exits_1(tmp_path):
    path = make_split(tmp_path / "tree")
    (tmp_path / "tree" / "courses" / "cse.json").write_text("[]", encoding="utf-8")
    desc, sources = empty_inputs(tmp_path)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(ROOT / "src"))
    r = subprocess.run([str(PY), "-m", "advisor.knowledge.ingest", "--catalog", str(path),
                        "--descriptions", str(desc), "--sources", str(sources),
                        "--db", str(tmp_path / "db"), "--manifest", str(tmp_path / "m.jsonl")],
                       capture_output=True, text=True, cwd=tmp_path, env=env, timeout=120)
    assert r.returncode == 1, r.stderr
    assert "cse.json" in r.stderr
    assert "Traceback" not in r.stderr
    assert not (tmp_path / "m.jsonl").exists()


def test_ac6_missing_catalog_path_in_each_caller(tmp_path):
    missing = tmp_path / "nope.json"
    with pytest.raises(FileNotFoundError):
        load_catalog(missing)
    with pytest.raises(FileNotFoundError):
        create_app(missing)
    desc, _ = empty_inputs(tmp_path)
    with pytest.raises(CatalogError):
        Toolbox(catalog_path=missing, descriptions_path=desc)
    # AMBIGUOUS: no spec says which type ingest uses today for a missing catalog.
    with pytest.raises((KnowledgeError, FileNotFoundError)):
        ingest(missing, tmp_path)
    assert not (tmp_path / "out-run").exists()


def test_ac6_rejected_content_keeps_callers_error_types(tmp_path):
    path = dump(tmp_path / "list.json", [DEGREE_PARTS])
    desc, _ = empty_inputs(tmp_path)
    for call in (lambda: load_catalog(path), lambda: create_app(path),
                 lambda: Toolbox(catalog_path=path, descriptions_path=desc)):
        with pytest.raises(CatalogError):
            call()
