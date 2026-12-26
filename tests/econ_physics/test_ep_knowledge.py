"""AC-15, AC-25 and section 6 of specs/econ-physics.md: the index of all four majors (fake
embedder) and the new source pages."""
import json
import re
from urllib.parse import urlparse

import pytest

from advisor.knowledge.chunks import load_source
from advisor.knowledge.ingest import build_index
from advisor.tools import Toolbox

from corpus_helpers import fake_embed
from ep_helpers import (ALL_PATHS, CARD_SENTENCE, MAJORS, NEW, PATHS_BY_MAJOR, degree_file,
                        git_show, used_ids)
from mc_helpers import DESCRIPTIONS, ROOT, SOURCES, fake_store, manifest_rows
from test_mc_sources import EMAIL
from cs_math_card import CS_MATH_CARD, assert_cs_math_card

# specs/math-chem-bio.md section 5: all six College majors; its index is built from all seven.
GEN_ED_TAGS = ["biology", "chemistry", "cs", "econ", "math", "physics"]
SEVEN = [ALL_PATHS[0].parent / f"{m}.json"
         for m in ("biology", "chemistry", "cs", "econ", "hcde", "math", "physics")]
QUERIES = ["How do I apply to the major?", "admission requirements", "degree requirements",
           "advising", "general education credits", "which quarter is it offered",
           "Economics courses", "intro physics", "capstone", "electives",
           "How do I apply to the HCDE major?", "Allen School admission", "CSE 332 prerequisites"]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    missing = [p.name for p in SEVEN if not p.is_file()]
    assert not missing, f"degree files that do not exist yet: {missing}"
    base = tmp_path_factory.mktemp("seven-ep")
    manifest, db = base / "chunks.jsonl", base / "db"
    build_index(SEVEN, DESCRIPTIONS, SOURCES, db, manifest,
                embed=fake_embed, embedder_name="fake-ep")
    return {"rows": manifest_rows(manifest), "db": db, "manifest": manifest}


# ---------------------------------------------------------------- AC-15

@pytest.mark.smoke
@pytest.mark.parametrize("major", MAJORS)
def test_ac15_search_returns_only_the_majors_chunks_or_all(built, monkeypatch, major):
    fake_store(monkeypatch, built["db"], fake_embed, "fake-ep")
    tags = {r["id"]: r["degrees"] for r in built["rows"]}
    box = Toolbox(catalog_path=PATHS_BY_MAJOR[major])
    own = 0
    others = [r for r in built["rows"] if major not in r["degrees"] and "all" not in r["degrees"]]
    # also ask for other majors' chunks by their own words
    probes = [f"{r['title']} {r['text'][:150]}" for r in others[::max(1, len(others) // 40)]]
    for query in QUERIES + probes:
        res = box.run("search_knowledge", {"query": query})
        assert res.ok is True, res.content
        for r in res.content["results"]:
            assert major in tags[r["id"]] or tags[r["id"]] == ["all"], (query[:60], r["id"],
                                                                        tags[r["id"]])
            own += major in tags[r["id"]]
    assert own > 20


@pytest.mark.parametrize("major", NEW)
def test_ac15_degree_chunks_of_a_new_major(built, major):
    mine = [r for r in built["rows"] if r["degrees"] == [major] and r["type"] != "prose"]
    assert mine and all(r["id"].startswith(f"{major}-") for r in mine)
    cards = sorted(r["course_id"] for r in mine if r["type"] == "course_card")
    assert cards == sorted(used_ids(major))
    reqs = [r for r in mine if r["type"] == "requirement"]
    assert len(reqs) >= len(degree_file(major)["degree"]["requirements"])
    short = {"econ": "Economics", "physics": "Physics"}[major]
    for r in reqs:
        assert "CS B.S." not in r["title"] + r["text"], r["id"]
        assert f"{short} B." in r["title"] + "\n" + r["text"], r["id"]
    assert len([r for r in mine if r["type"] == "gen_ed"]) == 1


def test_contract_only_labeled_requirement_cards_have_the_sentence(built):
    reqs = [r for r in built["rows"] if r["type"] == "requirement"]
    physics = [r for r in reqs if r["degrees"] == ["physics"]]
    labeled = [r for r in physics if r["text"].rstrip().endswith(CARD_SENTENCE)]
    names = [x["name"] for x in degree_file("physics")["degree"]["requirements"]]
    for name in names:
        assert any(name in r["title"] + r["text"] for r in labeled), name
    # specs/math-chem-bio.md: Chemistry and Biology have labeled requirements too
    bad = [r["id"] for r in reqs
           if r["degrees"] not in (["physics"], ["chemistry"], ["biology"])
           and CARD_SENTENCE in r["text"]]
    assert not bad, bad


def test_ac15_the_committed_manifest_is_current(built):
    committed = (ROOT / "data" / "knowledge" / "chunks.jsonl").read_bytes()
    assert committed == built["manifest"].read_bytes()


# ---------------------------------------------------------------- AC-25

def test_ac25_cs_and_hcde_chunks_are_as_before_except_the_gen_ed_page(built):
    before = [json.loads(x) for x in
              git_show("data/knowledge/chunks.jsonl").splitlines()]
    old = {r["id"]: r for r in before if set(r["degrees"]) & {"cs", "hcde", "all"}}
    assert len(old) > 400
    now = {r["id"]: r for r in built["rows"] if set(r["degrees"]) & {"cs", "hcde", "all"}}
    assert sorted(set(old) - set(now)) == [], "chunks disappeared"
    assert sorted(set(now) - set(old)) == [], "CS or HCDE searches gained chunks"
    bad = []
    for cid, want in old.items():
        if want["type"] == "prose" and cid.startswith("uw-gen-ed-"):
            want = dict(want, degrees=GEN_ED_TAGS)
        # specs/math-chem-bio.md section 4: CS's mathematics requirement is now a sequence, so
        # the text of its card, and only that, may differ.
        if cid == CS_MATH_CARD:
            assert_cs_math_card(now[cid]["text"])
            want = dict(want, text=now[cid]["text"])
        if now[cid] != want:
            bad.append((cid, sorted(k for k in want if now[cid].get(k) != want[k])))
    assert not bad, f"{len(bad)} chunks changed: {bad[:10]}"


# ---------------------------------------------------------------- section 6: source pages

def address(url):
    parsed = urlparse(url)
    return (parsed.netloc.removeprefix("www.") + parsed.path).rstrip("/")


def pages(major):
    return {p.name: load_source(p) for p in sorted(SOURCES.glob("*.md"))
            if load_source(p).degrees == (major,)}


@pytest.mark.parametrize("major,wanted", [
    ("econ", ["econ.washington.edu/bachelor-arts", "econ.washington.edu/admissions",
              "econ.washington.edu/preliminary-course-offerings"]),
    ("physics", ["phys.washington.edu/physics-bs-degree-requirements",
                 "phys.washington.edu/comprehensive-applied-physics-track-electives",
                 "phys.washington.edu/capstone-options", "phys.washington.edu/admissions",
                 "phys.washington.edu/advising-student-services"]),
])
def test_contract_source_pages_of_a_new_major(major, wanted):
    found = [address(d.source) for d in pages(major).values()]
    assert not sorted(set(wanted) - set(found)), ("missing", sorted(set(wanted) - set(found)), found)
    assert all(d.source.startswith("https://") and len(d.body) > 200
               for d in pages(major).values())
    advising = address(degree_file(major)["degree"]["advising"]["url"])
    assert advising in found, (advising, found)


def test_contract_physics_continuation_page_is_there():
    assert len(pages("physics")) >= 6, sorted(pages("physics"))


def test_contract_the_gen_ed_page_is_tagged_for_three_majors():
    assert sorted(load_source(SOURCES / "uw-gen-ed.md").degrees) == GEN_ED_TAGS


@pytest.mark.parametrize("major", NEW)
def test_contract_pages_hold_no_personal_email(major):
    """Office phone numbers and shared mailboxes may stay (spec, "Settled after the first test
    run"); individual people's contacts may not."""
    assert pages(major), "no pages"
    # dso: the mailbox of the university's Disability Services Office, not of a person
    shared = re.compile(r"econ|phys|advis|ugrad|undergrad|admi|office|info|^dso$", re.I)
    for name, doc in pages(major).items():
        personal = [e for e in EMAIL.findall(doc.body) if not shared.search(e.split("@")[0])]
        assert personal == [], (name, personal)
