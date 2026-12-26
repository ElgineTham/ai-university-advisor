"""AC-21 (search never mixes), section 2's search cards and section 5's index, on the seven real
majors with a fake embedder."""
import json
import re

import pytest

from advisor.knowledge.ingest import build_index
from advisor.tools import Toolbox

from corpus_helpers import fake_embed
from ep_helpers import CARD_SENTENCE
from mc_helpers import DESCRIPTIONS, ROOT, SOURCES, fake_store, manifest_rows
from mcb_helpers import (ALL_PATHS, MAJORS, NEW, SEQUENCE_SENTENCE, degree_file, ep, listed,
                         used_ids)

QUERIES = ["How do I apply to the major?", "admission requirements", "degree requirements",
           "advising", "general education credits", "which quarter is it offered",
           "organic chemistry sequence", "calculus sequence", "intro physics", "electives",
           "lab courses", "How do I apply to the HCDE major?", "Allen School admission"]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    missing = [p.name for p in ALL_PATHS if not p.is_file()]
    assert not missing, f"degree files that do not exist yet: {missing}"
    base = tmp_path_factory.mktemp("seven")
    manifest, db = base / "chunks.jsonl", base / "db"
    build_index(ALL_PATHS, DESCRIPTIONS, SOURCES, db, manifest,
                embed=fake_embed, embedder_name="fake-mcb")
    return {"rows": manifest_rows(manifest), "db": db, "manifest": manifest}


@pytest.mark.parametrize("major", [
    pytest.param(m, marks=pytest.mark.smoke) if m in NEW else m for m in MAJORS])
def test_ac21_search_returns_only_the_majors_chunks_or_all(built, monkeypatch, major):
    fake_store(monkeypatch, built["db"], fake_embed, "fake-mcb")
    tags = {r["id"]: r["degrees"] for r in built["rows"]}
    box = Toolbox(catalog_path=ep.PATHS_BY_MAJOR[major])
    own = 0
    others = [r for r in built["rows"] if major not in r["degrees"] and "all" not in r["degrees"]]
    probes = [f"{r['title']} {r['text'][:150]}" for r in others[::max(1, len(others) // 30)]]
    for query in QUERIES + probes:
        res = box.run("search_knowledge", {"query": query})
        assert res.ok is True, res.content
        for r in res.content["results"]:
            assert major in tags[r["id"]] or tags[r["id"]] == ["all"], (query[:60], r["id"],
                                                                        tags[r["id"]])
            own += major in tags[r["id"]]
    assert own > 10


def requirement_rows(built, major):
    return [r for r in built["rows"] if r["degrees"] == [major] and r["type"] == "requirement"]


def card_of(built, major, requirement):
    """The card of a degree requirement: the one whose title names it."""
    name = requirement["name"]
    found = [r for r in requirement_rows(built, major)
             if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", r["title"])
             and "admission" not in r["title"].lower()]
    if len(found) > 1:
        found = [r for r in found if r["title"].rstrip().endswith(name)] or found
    assert len(found) == 1, (major, name, [r["title"] for r in requirement_rows(built, major)])
    return found[0]["text"]


@pytest.mark.parametrize("major", NEW)
def test_ac16_course_cards_and_requirement_cards_of_a_new_major(built, major):
    mine = [r for r in built["rows"] if r["degrees"] == [major] and r["type"] != "prose"]
    assert mine and all(r["id"].startswith(f"{major}-") for r in mine)
    cards = sorted(r["course_id"] for r in mine if r["type"] == "course_card")
    assert cards == sorted(used_ids(major))
    reqs = requirement_rows(built, major)
    assert len(reqs) >= len(degree_file(major)["degree"]["requirements"])
    audience = degree_file(major)["degree"]["audience"]
    for r in reqs:
        assert "CS B.S." not in r["title"] + r["text"], r["id"]
        assert audience in r["title"] + "\n" + r["text"], r["id"]
    assert len([r for r in mine if r["type"] == "gen_ed"]) == 1


@pytest.mark.parametrize("major", [*NEW, "cs"])
def test_ac14_a_sequence_card_lists_every_option_and_says_one_whole_sequence(built, major):
    seqs = [r for r in degree_file(major)["degree"]["requirements"] if r["type"] == "sequence"]
    assert seqs
    bad = []
    for req in seqs:
        text = card_of(built, major, req)
        if SEQUENCE_SENTENCE not in text:
            bad.append((req["id"], "sentence missing"))
        for opt in req["options"]:
            if opt["label"] not in text:
                bad.append((req["id"], opt["id"], "label missing"))
            for slot in opt["slots"]:
                if len(slot) > 1 and " or ".join(slot) not in text:
                    bad.append((req["id"], opt["id"], "not written as", " or ".join(slot)))
                elif len(slot) == 1 and slot[0] not in text:
                    bad.append((req["id"], opt["id"], slot[0], "missing"))
        if (CARD_SENTENCE in text) is not bool(req.get("own_courses")):
            bad.append((req["id"], "one-use sentence", bool(req.get("own_courses"))))
    assert not bad, bad


def test_ac14_only_sequence_cards_say_one_whole_sequence(built):
    bad = []
    for r in built["rows"]:
        if SEQUENCE_SENTENCE in r["text"]:
            (major,) = r["degrees"]
            names = [x["name"] for x in degree_file(major)["degree"]["requirements"]
                     if x["type"] == "sequence"]
            if r["type"] != "requirement" or not any(n in r["title"] for n in names):
                bad.append((r["id"], r["title"]))
    assert not bad, bad


@pytest.mark.parametrize("major", NEW)
def test_contract_labeled_cards_of_a_new_major_keep_the_one_use_sentence(built, major):
    bad = []
    for req in degree_file(major)["degree"]["requirements"]:
        if req["type"] == "sequence":
            continue
        text = card_of(built, major, req)
        if (CARD_SENTENCE in text) is not bool(req.get("own_courses")):
            bad.append((req["name"], bool(req.get("own_courses"))))
    assert not bad, bad


def test_ac16_the_committed_manifest_is_current(built):
    committed = (ROOT / "data" / "knowledge" / "chunks.jsonl").read_bytes()
    assert committed == built["manifest"].read_bytes()


def test_ac16_listed_courses_of_the_new_majors_are_all_in_cards(built):
    ids = {(r["degrees"][0], r.get("course_id")) for r in built["rows"]
           if r["type"] == "course_card"}
    for major in NEW:
        named = {c for r in degree_file(major)["degree"]["requirements"] for c in listed(r)}
        assert not sorted(c for c in named if (major, c) not in ids), major


def test_contract_the_rows_are_json_with_a_known_degree(built):
    assert all(set(r["degrees"]) <= set(MAJORS) | {"all"} for r in built["rows"])
    assert len({r["id"] for r in built["rows"]}) == len(built["rows"])
    json.dumps(built["rows"])
