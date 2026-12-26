"""AC-16, AC-17, AC-23, AC-24, AC-26 (manifest): build_index and the CLI."""
import dataclasses
import gc
import json
import os
import subprocess

import pytest

from advisor.knowledge import SourceError, StoreError
from advisor.knowledge.chunks import chunk_document, load_sources, make_structured_chunks
from advisor.knowledge.ingest import IngestReport, build_index
from advisor.knowledge.store import ChunkStore
from corpus_helpers import (PY, ROOT, fake_embed, mini_cat, mini_desc, write_doc,
                            write_inputs)

KEYS = {"id", "text", "title", "source", "type", "degrees", "course_id"}


def run(paths, name="fake-v1"):
    return build_index(embed=fake_embed, embedder_name=name, **paths)


def count(paths, name="fake-v1"):
    s = ChunkStore(paths["db_path"], embed=fake_embed, embedder_name=name)
    n = s.count()
    del s
    gc.collect()
    return n


# ---------------------------------------------------------------- AC-16

def test_ac16_report_manifest_store(tmp_path):
    paths = write_inputs(tmp_path)
    rep = run(paths)
    assert isinstance(rep, IngestReport)
    assert dataclasses.is_dataclass(rep)
    with pytest.raises(dataclasses.FrozenInstanceError):
        rep.total = 0
    assert (rep.course_cards, rep.requirements, rep.gen_ed, rep.prose,
            rep.sources, rep.total) == (4, 3, 1, 3, 1, 11)
    assert rep.embedder_name == "fake-v1"

    raw = paths["manifest_path"].read_bytes()
    assert raw.endswith(b"\n") and not raw.endswith(b"\n\n")
    lines = raw.decode("utf-8").split("\n")[:-1]
    assert len(lines) == 11
    for ln in lines:
        assert set(json.loads(ln)) == KEYS
    ids = [json.loads(ln)["id"] for ln in lines]
    assert ids == ["cse-121-card", "cse-122-card", "cse-311-card", "phys-121-card",
                   "cs-requirement-01", "cs-requirement-02", "cs-requirement-03",
                   "uw-gen-ed-requirements",
                   "admissions-faq-001", "admissions-faq-002", "admissions-faq-003"]
    assert count(paths) == 11


def test_ac16_manifest_exact_format(tmp_path):
    paths = write_inputs(tmp_path)
    run(paths)
    expected_chunks = (make_structured_chunks(mini_cat(), mini_desc())
                       + [c for d in load_sources(paths["sources_dir"])
                          for c in chunk_document(d)])
    expected = "".join(json.dumps(c.to_dict(), ensure_ascii=False, sort_keys=True) + "\n"
                       for c in expected_chunks)
    assert paths["manifest_path"].read_bytes() == expected.encode("utf-8")


def test_ac16_second_run_identical_no_duplicates(tmp_path):
    paths = write_inputs(tmp_path)
    run(paths)
    first = paths["manifest_path"].read_bytes()
    rep2 = run(paths)
    assert paths["manifest_path"].read_bytes() == first
    assert rep2.total == 11
    assert count(paths) == 11
    s = ChunkStore(paths["db_path"], embed=fake_embed, embedder_name="fake-v1")
    assert [c.id for c in s.all_chunks()] == sorted(
        json.loads(ln)["id"] for ln in first.decode().splitlines())


def test_ac16_rebuild_drops_stale_chunks(tmp_path):
    paths = write_inputs(tmp_path)
    run(paths)
    (paths["sources_dir"] / "admissions-faq.md").unlink()
    rep = run(paths)
    assert rep.prose == 0 and rep.sources == 0 and rep.total == 8
    assert count(paths) == 8
    assert len(paths["manifest_path"].read_text(encoding="utf-8").splitlines()) == 8


def test_ac16_multiple_docs_in_filename_order(tmp_path):
    paths = write_inputs(tmp_path)
    write_doc(paths["sources_dir"], name="aaa-first.md", body="Only para.")
    rep = run(paths)
    assert rep.sources == 2 and rep.prose == 4
    ids = [json.loads(ln)["id"] for ln in
           paths["manifest_path"].read_text(encoding="utf-8").splitlines()]
    assert ids[8:] == ["aaa-first-001", "admissions-faq-001", "admissions-faq-002",
                       "admissions-faq-003"]


# ---------------------------------------------------------------- AC-17

def test_ac17_mismatch_after_build(tmp_path):
    paths = write_inputs(tmp_path)
    run(paths, "fake-v1")
    with pytest.raises(StoreError) as ei:
        ChunkStore(paths["db_path"], embed=fake_embed, embedder_name="fake-v2")
    assert "fake-v1" in str(ei.value) and "fake-v2" in str(ei.value)
    assert count(paths, "fake-v1") == 11


# ---------------------------------------------------------------- AC-23

def _bytes(paths):
    return paths["manifest_path"].read_bytes()


def _fail_cases():
    return {
        "invalid_json": (lambda p: p["descriptions_path"].write_text("{not json"),
                         SourceError, None),
        "empty_description": (lambda p: p["descriptions_path"].write_text(json.dumps(
            {"CSE 311": {"description": "", "source": "https://example.edu/cse"}})),
            SourceError, "CSE 311"),
        "whitespace_description": (lambda p: p["descriptions_path"].write_text(json.dumps(
            {"CSE 311": {"description": "   ", "source": "https://example.edu/cse"}})),
            SourceError, "CSE 311"),
        "missing_description_key": (lambda p: p["descriptions_path"].write_text(json.dumps(
            {"CSE 311": {"source": "https://example.edu/cse"}})),
            SourceError, "CSE 311"),
        "http_source": (lambda p: p["descriptions_path"].write_text(json.dumps(
            {"CSE 311": {"description": "ok text", "source": "http://example.edu/cse"}})),
            SourceError, "CSE 311"),
        "not_an_object": (lambda p: p["descriptions_path"].write_text("[]"),
                          SourceError, None),
        "missing_file": (lambda p: p["descriptions_path"].unlink(), SourceError, None),
        "malformed_doc": (lambda p: (p["sources_dir"] / "broken-doc.md").write_text(
            "no front matter at all\n", encoding="utf-8"), SourceError, "broken-doc.md"),
    }


@pytest.mark.parametrize("case", sorted(_fail_cases()))
def test_ac23_failures_leave_everything_untouched(tmp_path, case):
    paths = write_inputs(tmp_path)
    run(paths)
    before = _bytes(paths)
    assert count(paths) == 11
    mutate, exc, needle = _fail_cases()[case]
    mutate(paths)
    with pytest.raises(exc) as ei:
        run(paths)
    assert str(ei.value)
    if needle:
        assert needle in str(ei.value)
    assert _bytes(paths) == before
    assert count(paths) == 11


def test_ac23_failure_on_fresh_paths_creates_no_manifest(tmp_path):
    paths = write_inputs(tmp_path)
    paths["descriptions_path"].write_text("{broken")
    with pytest.raises(SourceError):
        run(paths)
    assert not paths["manifest_path"].exists()


# ---------------------------------------------------------------- AC-26 (manifest)

def test_ac26_unicode_through_manifest_and_store(tmp_path):
    paths = write_inputs(tmp_path, sources=False)
    write_doc(paths["sources_dir"], name="uni-doc.md", body="Café — naïve résumé")
    run(paths)
    text = paths["manifest_path"].read_text(encoding="utf-8")
    assert "Café — naïve résumé" in text
    assert "\\u" not in text
    s = ChunkStore(paths["db_path"], embed=fake_embed, embedder_name="fake-v1")
    assert s.get("uni-doc-001").text == "Admissions FAQ\n\nCafé — naïve résumé"


# ---------------------------------------------------------------- AC-24

def _cli(args, cwd=None):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run([str(PY), "-m", "advisor.knowledge.ingest", *args],
                          capture_output=True, text=True, cwd=cwd or ROOT, env=env,
                          timeout=120)


def test_ac24_cli_missing_sources_exits_1(tmp_path):
    paths = write_inputs(tmp_path)
    r = _cli(["--catalog", str(paths["catalog_path"]),
              "--descriptions", str(paths["descriptions_path"]),
              "--sources", str(tmp_path / "no-such-dir"),
              "--db", str(paths["db_path"]),
              "--manifest", str(paths["manifest_path"])])
    assert r.returncode == 1
    assert r.stderr.strip() != ""
    assert "Traceback" not in r.stderr
    assert not paths["manifest_path"].exists()


def test_ac24_cli_missing_descriptions_exits_1(tmp_path):
    paths = write_inputs(tmp_path)
    r = _cli(["--catalog", str(paths["catalog_path"]),
              "--descriptions", str(tmp_path / "nope.json"),
              "--sources", str(paths["sources_dir"]),
              "--db", str(paths["db_path"]),
              "--manifest", str(paths["manifest_path"])])
    assert r.returncode == 1
    assert r.stderr.strip() != ""
    assert "Traceback" not in r.stderr
    assert not paths["manifest_path"].exists()


# ---------------------------------------------------------------- step 4: duplicate ids

def test_ingest_duplicate_chunk_id_leaves_everything_untouched(tmp_path):
    from advisor.knowledge import IngestError
    paths = write_inputs(tmp_path)
    run(paths)
    before = _bytes(paths)
    assert count(paths) == 11
    cat = mini_cat()
    cat["courses"]["A-B"] = dict(cat["courses"]["CSE 121"])
    cat["courses"]["A B"] = dict(cat["courses"]["CSE 121"])
    # Only courses the degree uses are indexed (specs/hcde-data.md section 5).
    cat["degree"]["requirements"].append(
        {"name": "Both", "type": "all_of", "courses": ["A-B", "A B"]})
    paths["catalog_path"].write_text(json.dumps(cat), encoding="utf-8")
    with pytest.raises(IngestError) as ei:
        run(paths)
    assert "a-b-card" in str(ei.value)
    assert _bytes(paths) == before
    assert count(paths) == 11
    s = ChunkStore(paths["db_path"], embed=fake_embed, embedder_name="fake-v1")
    assert s.get("cse-311-card") is not None
    assert s.get("a-b-card") is None


# ---------------------------------------------------------------- embedder mismatch

def test_ingest_embedder_mismatch_raises_store_error_manifest_untouched(tmp_path):
    paths = write_inputs(tmp_path)
    run(paths, "fake-v1")
    before = _bytes(paths)
    with pytest.raises(StoreError):
        run(paths, "fake-v2")
    assert _bytes(paths) == before
    assert count(paths, "fake-v1") == 11


# ---------------------------------------------------------------- telemetry

def test_telemetry_is_off(tmp_path, monkeypatch):
    import chromadb
    seen = []
    real = chromadb.PersistentClient

    def spy(*a, **kw):
        seen.append(kw.get("settings"))
        return real(*a, **kw)

    monkeypatch.setattr(chromadb, "PersistentClient", spy)
    paths = write_inputs(tmp_path)
    run(paths)
    if not seen:
        pytest.skip("store does not construct chromadb.PersistentClient via the module attribute")
    assert all(s is not None and s.anonymized_telemetry is False for s in seen)


# ---------------------------------------------------------------- CLI success (default embedder)

def _default_model_cached():
    d = os.path.expanduser("~/.cache/chroma/onnx_models/all-MiniLM-L6-v2/onnx")
    return all(os.path.exists(os.path.join(d, f))
               for f in ("model.onnx", "tokenizer.json", "config.json"))


needs_model = pytest.mark.skipif(
    not _default_model_cached(),
    reason="default chroma embedding model not cached locally; tests never download it")


@needs_model
def test_ac24_cli_success_mini_paths(tmp_path):
    paths = write_inputs(tmp_path)
    r = _cli(["--catalog", str(paths["catalog_path"]),
              "--descriptions", str(paths["descriptions_path"]),
              "--sources", str(paths["sources_dir"]),
              "--db", str(paths["db_path"]),
              "--manifest", str(paths["manifest_path"])], cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    out = r.stdout.strip()
    assert len(out.splitlines()) == 1
    import re
    assert "11" in out
    for n, t in ((4, "course_card"), (3, "requirement"), (1, "gen_ed"), (3, "prose")):
        assert re.search(rf"\b{n} {t}\b", out), (n, t, out)
    assert len(paths["manifest_path"].read_text(encoding="utf-8").splitlines()) == 11


@needs_model
def test_ac24_cli_default_paths_resolve_against_project_root(tmp_path):
    cwd = tmp_path / "elsewhere"
    cwd.mkdir()
    r = _cli(["--db", str(tmp_path / "db"), "--manifest", str(tmp_path / "m.jsonl")],
             cwd=cwd)
    assert r.returncode == 0, r.stderr
    out = r.stdout.strip()
    assert len(out.splitlines()) == 1
    import re
    # specs/major-choice.md: the default is every degree file, so the counts cover all majors.
    rows = [json.loads(ln) for ln in
            (tmp_path / "m.jsonl").read_text(encoding="utf-8").splitlines()]
    assert sum(r["type"] == "course_card" and r["degrees"] == ["cs"] for r in rows) == 103
    assert sum(r["type"] == "requirement" and r["degrees"] == ["cs"] for r in rows) == 8
    assert sum(r["type"] == "gen_ed" for r in rows) == 7  # specs/math-chem-bio.md: seven majors
    for t in ("course_card", "requirement", "gen_ed"):
        n = sum(r["type"] == t for r in rows)
        assert re.search(rf"\b{n} {t}\b", out), (n, t, out)
