"""Section 4: one index for all majors (AC-7, 13, 17). Fake embedders only."""
import hashlib
import json
import os
import shutil
import subprocess
from urllib.parse import urlparse

import pytest

from advisor.knowledge import SourceError
from advisor.knowledge.chunks import load_source
from advisor.knowledge.ingest import build_index
from advisor.tools import Toolbox

from corpus_helpers import PY, fake_embed, write_doc
from cs_math_card import CS_MATH_CARD, assert_cs_math_card
from hcde_helpers import cs_ids, hcde_ids
from mc_helpers import (ALL_MAJORS, CS_PATH, DESCRIPTIONS, HCDE_PATH, ROOT, SOURCES, course,
                        fake_store, manifest_rows, mini, recorded, write)
from tools_helpers import kw_embed, make_store

QUERIES = recorded("cs_queries.json")
HCDE_QUERIES = ["How do I apply to the HCDE major?", "HCDE 310 prerequisites",
                "How do I apply to the CS major?", "Allen School admission",
                "engineering placement requirements", "natural sciences", "advising",
                "general education credits", "CSE 332 data structures"]
PAGES = [
    "www.hcde.washington.edu/bs/requirements/2024",
    "www.hcde.washington.edu/bs/requirements/2024/natural-sciences",
    "www.hcde.washington.edu/bs/requirements/2024/engineering-fundamentals",
    "www.hcde.washington.edu/bs/admissions",
    "www.hcde.washington.edu/bs/policies",
    "www.hcde.washington.edu/bs/schedule",
    "www.hcde.washington.edu/advising",
    "www.engr.washington.edu/current/engineering-undeclared/placement-requirements",
    "www.engr.washington.edu/current/engineering-undeclared/placement-faqs",
]


def address(url):
    parsed = urlparse(url)
    return (parsed.netloc + parsed.path).rstrip("/")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    base = tmp_path_factory.mktemp("both")
    manifest, db = base / "chunks.jsonl", base / "db"
    report = build_index(ALL_MAJORS, DESCRIPTIONS, SOURCES, db, manifest,
                         embed=fake_embed, embedder_name="fake-mc")
    return {"rows": manifest_rows(manifest), "db": db, "report": report, "manifest": manifest}


def by_tag(rows, tag):
    return [r for r in rows if r["degrees"] == [tag]]


# ---------------------------------------------------------------- AC-13

def cs_side(rows):
    return {r["id"]: r for r in rows if set(r["degrees"]) & {"cs", "all"}}


def test_ac13_every_cs_chunk_has_the_same_id_title_text_and_tags(built):
    before, now = recorded("before_cs_chunks.json"), cs_side(built["rows"])
    assert len(before) == 400
    assert sorted(set(before) - set(now)) == [], "CS chunks disappeared"
    assert sorted(set(now) - set(before)) == [], "CS searches gained chunks"
    bad = []
    for cid, want in before.items():
        row = now[cid]
        got = (row["title"], hashlib.sha256(row["text"].encode("utf-8")).hexdigest(),
               row["degrees"])
        # specs/math-chem-bio.md section 5: the page is tagged for all six College majors; the
        # chunk made from cs.json stays cs.
        if cid == "uw-gen-ed-requirements":
            tags = ["cs"]
        elif cid.startswith("uw-gen-ed-"):
            tags = ["biology", "chemistry", "cs", "econ", "math", "physics"]
        else:
            tags = want["degrees"]
        # specs/math-chem-bio.md section 4: the mathematics card lists the two sequences.
        text_sha256 = want["text_sha256"]
        if cid == CS_MATH_CARD:
            assert_cs_math_card(row["text"])
            text_sha256 = got[1]
        if got != (want["title"], text_sha256, tags):
            bad.append(cid)
    assert not bad, f"{len(bad)} CS chunks changed: {bad[:10]}"


def test_ac13_the_gen_ed_chunk_was_tagged_all_and_is_now_cs(built):
    assert recorded("before_cs_chunks.json")["uw-gen-ed-requirements"]["degrees"] == ["all"]
    assert cs_side(built["rows"])["uw-gen-ed-requirements"]["degrees"] == ["cs"]


def test_ac13_the_committed_manifest_is_current(built):
    committed = (ROOT / "data" / "knowledge" / "chunks.jsonl").read_bytes()
    assert committed == built["manifest"].read_bytes()


def test_ac13_the_uw_gen_ed_page_is_tagged_cs(built):
    assert sorted(load_source(SOURCES / "uw-gen-ed.md").degrees) == [
        "biology", "chemistry", "cs", "econ", "math", "physics"]
    page =[r for r in built["rows"] if r["type"] == "prose" and r["id"].startswith("uw-gen-ed-")]
    before = recorded("before_cs_chunks.json")
    old = [i for i in before if i.startswith("uw-gen-ed-") and i != "uw-gen-ed-requirements"]
    assert len(old) == 14 and {r["id"] for r in page} == set(old)
    assert all(before[i]["degrees"] == ["all"] for i in old)
    assert all(r["degrees"] == ["biology", "chemistry", "cs", "econ", "math", "physics"]
               for r in page), [r["degrees"] for r in page]


def test_ac7_an_hcde_search_never_returns_a_uw_gen_ed_chunk(built, monkeypatch):
    """Each query is a chunk's own title and opening words, so that chunk is a close match."""
    fake_store(monkeypatch, built["db"], fake_embed, "fake-mc")
    page = [r for r in built["rows"] if r["id"].startswith("uw-gen-ed-")]
    assert len(page) == 15
    cs, hcde = Toolbox(catalog_path=CS_PATH), Toolbox(catalog_path=HCDE_PATH)
    found_by_cs = 0
    for r in page:
        query = f"{r['title']} {r['text'][:150]}"
        found_by_cs += any(x["id"].startswith("uw-gen-ed-") for x in search(cs, query))
        leaked = [x["id"] for x in search(hcde, query) if x["id"].startswith("uw-gen-ed-")]
        assert not leaked, (r["id"], leaked)
    assert found_by_cs >= 10, "the queries don't reach the page at all"


# ---------------------------------------------------------------- AC-27

def test_ac27_cs_only_index_is_the_cs_part_of_the_full_one(built, tmp_path):
    manifest = tmp_path / "m.jsonl"
    build_index(CS_PATH, DESCRIPTIONS, SOURCES, tmp_path / "db", manifest,
                embed=fake_embed, embedder_name="fake-mc")
    rows = manifest_rows(manifest)
    alone = {r["id"]: r for r in rows}
    assert len(alone) == len(rows)
    part = cs_side(built["rows"])
    assert sorted(alone) == sorted(part)
    differ = [i for i in part if alone[i] != part[i]]
    assert not differ, differ[:10]


def test_ac27_cli_with_only_cs_json(built, tmp_path):
    r = cli(tmp_path, ["--catalog", str(CS_PATH)])
    assert r.returncode == 0, r.stderr
    rows = manifest_rows(tmp_path / "m.jsonl")
    assert {x["id"]: x for x in rows} == cs_side(built["rows"])


def test_contract_hcde_only_index_skips_the_cs_pages(built, tmp_path):
    manifest = tmp_path / "m.jsonl"
    build_index(HCDE_PATH, DESCRIPTIONS, SOURCES, tmp_path / "db", manifest,
                embed=fake_embed, embedder_name="fake-mc")
    rows = {r["id"]: r for r in manifest_rows(manifest)}
    part = {r["id"]: r for r in built["rows"] if set(r["degrees"]) & {"hcde", "all"}}
    assert rows == part


# ---------------------------------------------------------------- tags and HCDE chunks

def test_contract_every_chunk_is_for_one_major_or_all(built):
    rows = built["rows"]
    assert len({r["id"] for r in rows}) == len(rows)
    for r in rows:
        assert r["degrees"] in (["biology"], ["chemistry"], ["cs"], ["econ"], ["hcde"], ["math"],
                                ["physics"], ["all"]) or (
            r["type"] == "prose" and r["id"].startswith("uw-gen-ed-")
            and r["degrees"] == ["biology", "chemistry", "cs", "econ", "math", "physics"]), (
            r["id"], r["degrees"])
        if r["type"] != "prose":
            assert r["degrees"] != ["all"], r["id"]


def test_contract_hcde_degree_chunks(built):
    made = [r for r in by_tag(built["rows"], "hcde") if r["type"] != "prose"]
    assert made and all(r["id"].startswith("hcde-") for r in made)
    assert not [r["id"] for r in by_tag(built["rows"], "cs") if r["id"].startswith("hcde-")]
    cards = [r for r in made if r["type"] == "course_card"]
    assert sorted(r["course_id"] for r in cards) == sorted(hcde_ids())
    cs_cards = [r for r in by_tag(built["rows"], "cs") if r["type"] == "course_card"]
    assert sorted(r["course_id"] for r in cs_cards) == sorted(cs_ids())
    reqs = [r for r in made if r["type"] == "requirement"]
    assert reqs
    for r in reqs:
        assert "HCDE B.S. requirement" in r["title"] + "\n" + r["text"], r["id"]
        assert "CS B.S." not in r["title"] + "\n" + r["text"], r["id"]
    (ge,) = [r for r in made if r["type"] == "gen_ed"]
    assert ge["id"].startswith("hcde-")
    assert ge["text"] != cs_side(built["rows"])["uw-gen-ed-requirements"]["text"]


def test_contract_hcde_source_pages():
    docs = {p.name: load_source(p) for p in sorted(SOURCES.glob("*.md"))}
    hcde = {name: d for name, d in docs.items() if d.degrees == ("hcde",)}
    assert sorted(address(d.source) for d in hcde.values()) == sorted(PAGES)
    assert all(d.source.startswith("https://") and len(d.body) > 200 for d in hcde.values())


def test_contract_sources_verification_has_a_row_per_hcde_page():
    found = list((ROOT / "data" / "knowledge").rglob("sources.verification.md"))
    assert len(found) == 1, found
    rows = [ln for ln in found[0].read_text(encoding="utf-8").splitlines() if ln.startswith("|")]
    for path in sorted(SOURCES.glob("*.md")):
        doc = load_source(path)
        if doc.degrees == ("hcde",):
            assert any(path.name in r or address(doc.source) in r for r in rows), path.name


# ---------------------------------------------------------------- AC-7

def search(box, query):
    res = box.run("search_knowledge", {"query": query})
    assert res.ok is True, res.content
    return res.content["results"]


@pytest.mark.parametrize("path,mid", [(CS_PATH, "cs"), (HCDE_PATH, "hcde")])
def test_ac7_a_search_returns_only_the_majors_chunks(built, monkeypatch, path, mid):
    fake_store(monkeypatch, built["db"], fake_embed, "fake-mc")
    tags = {r["id"]: r["degrees"] for r in built["rows"]}
    box, own = Toolbox(catalog_path=path), 0
    for query in QUERIES + HCDE_QUERIES:
        results = search(box, query)
        assert results, query
        for r in results:
            assert mid in tags[r["id"]] or tags[r["id"]] == ["all"], (query, r["id"],
                                                                      tags[r["id"]])
            own += mid in tags[r["id"]]
    assert own > 20


def test_ac7_cs_search_results_do_not_change_when_hcde_is_added(built, monkeypatch, tmp_path):
    """The Goal: "For CS students, plans and search results stay exactly as they are"."""
    sources = tmp_path / "sources"
    sources.mkdir()
    for p in SOURCES.glob("*.md"):
        if load_source(p).degrees != ("hcde",):
            shutil.copy(p, sources / p.name)
    alone = tmp_path / "db"
    build_index(CS_PATH, DESCRIPTIONS, sources, alone, tmp_path / "m.jsonl",
                embed=fake_embed, embedder_name="fake-mc")
    got = {}
    for db in (alone, built["db"]):
        with monkeypatch.context() as m:
            fake_store(m, db, fake_embed, "fake-mc")
            box = Toolbox(catalog_path=CS_PATH)
            got[db] = [search(box, q) for q in QUERIES]
    differ = [q for q, a, b in zip(QUERIES, got[alone], got[built["db"]]) if a != b]
    assert not differ, differ


def tagged_store(path, *tags):
    """One chunk per tag, all about admission."""
    from advisor.knowledge.chunks import Chunk
    from advisor.knowledge.store import ChunkStore

    ChunkStore(path, embed=kw_embed, embedder_name="fake-v1").add([
        Chunk(id=f"page-{t}", text=f"Admission apply deadline {t}", title=f"Admissions {t}",
              source="https://example.edu/adm", type="prose", degrees=(t,), course_id=None)
        for t in tags])


@pytest.mark.parametrize("path", [CS_PATH, HCDE_PATH], ids=["cs", "hcde"])
def test_contract_index_with_only_all_chunks_is_unavailable(monkeypatch, tmp_path, path):
    """A chunk tagged `all` alone counts as nothing for a major."""
    tagged_store(tmp_path / "kb", "all")
    fake_store(monkeypatch, tmp_path / "kb", kw_embed, "fake-v1")
    res = Toolbox(catalog_path=path).run("search_knowledge", {"query": "admission apply"})
    assert res.ok is False, res.content
    assert res.content["error"] == "knowledge_base_unavailable"


@pytest.mark.parametrize("path,mid", [(CS_PATH, "cs"), (HCDE_PATH, "hcde")])
def test_contract_one_own_chunk_is_enough_and_all_chunks_then_count(monkeypatch, tmp_path,
                                                                    path, mid):
    tagged_store(tmp_path / "kb", "all", mid)
    fake_store(monkeypatch, tmp_path / "kb", kw_embed, "fake-v1")
    results = search(Toolbox(catalog_path=path), "admission apply")
    assert sorted(r["id"] for r in results) == sorted(["page-all", f"page-{mid}"])


@pytest.mark.parametrize("path", [HCDE_PATH], ids=["hcde"])
def test_contract_index_with_nothing_for_the_major_is_unavailable(monkeypatch, tmp_path, path):
    """The index holds only CS chunks."""
    make_store(tmp_path / "kb")
    fake_store(monkeypatch, tmp_path / "kb", kw_embed, "fake-v1")
    res = Toolbox(catalog_path=path).run("search_knowledge", {"query": "admission apply"})
    assert res.ok is False, res.content
    assert res.content["error"] == "knowledge_base_unavailable"
    assert Toolbox(catalog_path=CS_PATH).run(
        "search_knowledge", {"query": "admission apply"}).ok is True


# ---------------------------------------------------------------- build_index and AC-17

def with_gen_ed(data):
    data["source"] = {"urls": ["https://www.washington.edu/x"]}
    data["gen_ed"] = {"slot_credits": 5, "total_credits": 10, "categories": [
        {"code": "RSN", "name": "Reasoning", "credits": 5}]}
    return data


def two_minis(tmp_path):
    a = write(tmp_path, with_gen_ed(mini()), "a.json")
    b = write(tmp_path, with_gen_ed(mini({"B 101": course()}, required=["B 101"], id="zz",
                                         short="ZZ")), "b.json")
    desc = write(tmp_path, {}, "desc.json")
    return a, b, desc


def build(tmp_path, catalogs, desc, tags):
    write_doc(tmp_path / "sources", degrees=tags)
    build_index(catalogs, desc, tmp_path / "sources", tmp_path / "db", tmp_path / "m.jsonl",
                embed=fake_embed, embedder_name="fake-mc")
    return manifest_rows(tmp_path / "m.jsonl")


@pytest.mark.parametrize("tags", ["all", "cs", "zz", "cs, zz"])
def test_ac17_all_and_loaded_ids_are_accepted(tmp_path, tags):
    a, b, desc = two_minis(tmp_path)
    rows = build(tmp_path, [a, b], desc, tags)
    ids = {r["id"] for r in rows}
    assert {"a-101-card", "cs-requirement-01", "zz-b-101-card", "zz-requirement-01"} <= ids
    assert all(r["degrees"] == ["zz"] for r in rows if r["id"].startswith("zz-"))
    assert {tuple(r["degrees"]) for r in rows if r["type"] == "prose"} == {
        tuple(sorted(tags.split(", ")))}


@pytest.mark.parametrize("tags", ["mars", "cs, mars", "all, mars", "CS"])
def test_ac17_an_unknown_major_is_a_source_error_and_writes_nothing(tmp_path, tags):
    a, b, desc = two_minis(tmp_path)
    with pytest.raises(SourceError):
        build(tmp_path, [a, b], desc, tags)
    assert not (tmp_path / "m.jsonl").exists()


def test_contract_a_page_only_for_an_unloaded_major_is_skipped(tmp_path):
    """`zz` is the id of another degree file in the same folder as the loaded one."""
    a, _, desc = two_minis(tmp_path)
    write_doc(tmp_path / "sources", name="shared.md", degrees="all", title="Shared page")
    rows = build(tmp_path, a, desc, "zz")
    assert {r["title"].split()[0] for r in rows if r["type"] == "prose"} == {"Shared"}
    assert not [r for r in rows if "zz" in r["degrees"] or r["id"].startswith("zz-")]


@pytest.mark.parametrize("tags", ["cs, zz", "all, zz"])
def test_contract_a_page_also_for_a_loaded_major_is_kept(tmp_path, tags):
    a, _, desc = two_minis(tmp_path)
    rows = build(tmp_path, a, desc, tags)
    assert [r for r in rows if r["type"] == "prose"]


@pytest.mark.parametrize("tags", ["mars", "zz, mars", "cs, mars"])
def test_ac17_unknown_next_to_an_unloaded_major_is_still_an_error(tmp_path, tags):
    a, _, desc = two_minis(tmp_path)
    with pytest.raises(SourceError):
        build(tmp_path, a, desc, tags)
    assert not (tmp_path / "m.jsonl").exists()


def test_ac17_a_degree_file_in_another_folder_does_not_count(tmp_path):
    (tmp_path / "one").mkdir()
    (tmp_path / "two").mkdir()
    a = write(tmp_path / "one", with_gen_ed(mini()), "a.json")
    write(tmp_path / "two", with_gen_ed(mini(id="zz", short="ZZ")), "b.json")
    desc = write(tmp_path, {}, "desc.json")
    with pytest.raises(SourceError):
        build(tmp_path, a, desc, "zz")
    assert not (tmp_path / "m.jsonl").exists()


CLI = """
import runpy, sys
import advisor.knowledge as kn
import advisor.knowledge.store as store
Real = store.ChunkStore
def fake(texts):
    return [[1.0, float(len(t) % 7) + 1.0, float(len(t) % 11) + 1.0] for t in texts]
def wrapper(path, *a, **k):
    return Real(path, embed=fake, embedder_name="fake-cli")
store.ChunkStore = wrapper
kn.ChunkStore = wrapper
sys.argv = ["ingest"] + sys.argv[1:]
runpy.run_module("advisor.knowledge.ingest", run_name="__main__")
"""


def cli(tmp_path, args):
    script = tmp_path / "run.py"
    script.write_text(CLI, encoding="utf-8")
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(ROOT / "src"))
    return subprocess.run([str(PY), str(script), "--db", str(tmp_path / "db"),
                           "--manifest", str(tmp_path / "m.jsonl"), *args],
                          capture_output=True, text=True, cwd=tmp_path, env=env, timeout=180)


def test_contract_cli_defaults_to_every_degree_file(built, tmp_path):
    r = cli(tmp_path, [])
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "m.jsonl").read_bytes() == built["manifest"].read_bytes()


def test_contract_cli_takes_catalog_several_times(tmp_path):
    a, b, desc = two_minis(tmp_path)
    write_doc(tmp_path / "sources", degrees="zz")
    r = cli(tmp_path, ["--catalog", str(a), "--catalog", str(b), "--descriptions", str(desc),
                       "--sources", str(tmp_path / "sources")])
    assert r.returncode == 0, r.stderr
    ids = {x["id"] for x in manifest_rows(tmp_path / "m.jsonl")}
    assert {"a-101-card", "zz-b-101-card"} <= ids
