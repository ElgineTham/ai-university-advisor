"""AC-1 .. AC-7, AC-25 and Chunk/errors contract: structured chunks."""
import copy
import dataclasses
import re

import pytest

import advisor.knowledge as kn
from advisor.knowledge.chunks import Chunk, make_structured_chunks
from corpus_helpers import mini_cat, mini_desc, mk

IDS = ["cse-121-card", "cse-122-card", "cse-311-card", "phys-121-card",
       "cs-requirement-01", "cs-requirement-02", "cs-requirement-03",
       "uw-gen-ed-requirements"]


def by_id():
    return {c.id: c for c in make_structured_chunks(mini_cat(), mini_desc())}


def test_contract_errors_hierarchy_and_reexport():
    from advisor.knowledge import errors
    for name in ("KnowledgeError", "SourceError", "StoreError", "IngestError"):
        assert getattr(kn, name) is getattr(errors, name)
    assert issubclass(errors.KnowledgeError, Exception)
    for sub in (errors.SourceError, errors.StoreError, errors.IngestError):
        assert issubclass(sub, errors.KnowledgeError)


def test_contract_chunk_frozen_to_dict():
    c = mk("a-b", degrees=("all", "cs"), type="course_card", course_id="CSE 1")
    assert dataclasses.is_dataclass(c)
    with pytest.raises(dataclasses.FrozenInstanceError):
        c.text = "changed"
    d = c.to_dict()
    assert set(d) == {"id", "text", "title", "source", "type", "degrees", "course_id"}
    assert d["degrees"] == ["all", "cs"] and isinstance(d["degrees"], list)
    assert d["id"] == "a-b" and d["course_id"] == "CSE 1" and d["type"] == "course_card"
    assert d["text"] == "some text" and d["title"] == "Title"
    assert d["source"] == "https://example.edu/x"


def test_ac1_count_and_order():
    chunks = make_structured_chunks(mini_cat(), mini_desc())
    assert len(chunks) == 8
    assert [c.id for c in chunks] == IDS
    assert all(isinstance(c, Chunk) for c in chunks)
    assert all(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", c.id) for c in chunks)


def test_ac1_cards_use_plain_string_sort():
    cat = mini_cat()
    base = cat["courses"]["CSE 121"]
    cat["courses"] = {"CSE 99": dict(base), "CSE 100": dict(base), "AMATH 1": dict(base)}
    cat["degree"]["requirements"] = cat["degree"]["requirements"][:1]
    ids = [c.id for c in make_structured_chunks(cat, {})]
    assert ids[:3] == ["amath-1-card", "cse-100-card", "cse-99-card"]


def test_ac2_cse311_card_exact():
    c = by_id()["cse-311-card"]
    assert c.text == ("CSE 311 Foundations of Computing I\nCredits: 4\n"
                      "Prerequisites (prereqs): (CSE 122 or CSE 143) and MATH 126\n"
                      "Unlocks: None\nOffered: Spring\nGen-ed areas: Reasoning\n"
                      "Description: Logic and proofs.")
    assert c.title == "CSE 311 Foundations of Computing I"
    assert c.type == "course_card"
    assert c.degrees == ("cs",)
    assert c.course_id == "CSE 311"
    assert c.source == "https://example.edu/cse"


def test_ac3_cse121_card_exact_no_description():
    c = by_id()["cse-121-card"]
    assert c.text == ("CSE 121 Intro I\nCredits: 4\nPrerequisites (prereqs): None\n"
                      "Unlocks: CSE 122\nOffered: Autumn, Winter, Spring, Summer\n"
                      "Gen-ed areas: None")
    assert len(c.text.split("\n")) == 6
    assert "Description:" not in c.text
    assert c.course_id == "CSE 121" and c.degrees == ("cs",)


def test_ac3_cse122_unlocks_and_fixed_term_order():
    lines = by_id()["cse-122-card"].text.split("\n")
    assert "Unlocks: CSE 311" in lines
    assert "Offered: Autumn, Winter" in lines
    assert "Prerequisites (prereqs): CSE 121" in lines


def test_ac3_phys121_card_offered_and_gened():
    lines = by_id()["phys-121-card"].text.split("\n")
    assert "Offered: None" in lines
    assert ("Gen-ed areas: Natural Sciences; "
            "Areas of Inquiry (any of A&H, SSc, NSc)") in lines
    assert "Credits: 5" in lines


def _cat_with(extra):
    cat = mini_cat()
    base = cat["courses"]["CSE 121"]
    for cid, prereqs in extra.items():
        c = dict(base)
        c["prereqs"] = prereqs
        c["title"] = "Extra"
        cat["courses"][cid] = c
    return cat


def _line(chunk, start):
    return [ln for ln in chunk.text.split("\n") if ln.startswith(start)][0]


def test_ac4_single_group_no_parens():
    cat = _cat_with({"X 100": [["MATH 125", "MATH 135"]]})
    c = {c.id: c for c in make_structured_chunks(cat, {})}["x-100-card"]
    assert _line(c, "Prerequisites") == "Prerequisites (prereqs): MATH 125 or MATH 135"


def test_ac4_two_groups_mixed():
    cat = _cat_with({"X 100": [["CSE 332"], ["MATH 208", "AMATH 352"]]})
    c = {c.id: c for c in make_structured_chunks(cat, {})}["x-100-card"]
    assert (_line(c, "Prerequisites")
            == "Prerequisites (prereqs): CSE 332 and (MATH 208 or AMATH 352)")


def test_ac4_unlocks_dedup_and_sorted():
    cat = _cat_with({"CSE 200": [["CSE 121", "CSE 122"], ["CSE 121", "MATH 1"]]})
    cards = {c.id: c for c in make_structured_chunks(cat, {})}
    assert _line(cards["cse-121-card"], "Unlocks") == "Unlocks: CSE 122, CSE 200"
    assert (_line(cards["cse-200-card"], "Prerequisites")
            == "Prerequisites (prereqs): (CSE 121 or CSE 122) and (CSE 121 or MATH 1)")


def test_ac5_requirement_chunks():
    c = by_id()
    assert c["cs-requirement-01"].text == (
        "CS B.S. requirement: Intro\nRule: Take all of these courses.\n"
        "Courses: CSE 121, CSE 122")
    assert c["cs-requirement-02"].text == (
        "CS B.S. requirement: Theory\nRule: Take 1 of these courses.\nCourses: CSE 311")
    assert c["cs-requirement-03"].text == (
        "CS B.S. requirement: Science\n"
        "Rule: Earn at least 5 credits from these courses.\nCourses: PHYS 121")
    for i, name in ((1, "Intro"), (2, "Theory"), (3, "Science")):
        r = c[f"cs-requirement-0{i}"]
        assert r.source == "https://example.edu/req"
        assert r.type == "requirement"
        assert r.title == f"CS B.S. requirement: {name}"
        assert r.degrees == ("cs",) and r.course_id is None


def test_ac5_requirement_ids_zero_padded_two_digits():
    cat = mini_cat()
    cat["degree"]["requirements"] = [
        {"name": f"R{i}", "type": "all_of", "courses": ["CSE 121"]} for i in range(10)]
    ids = [c.id for c in make_structured_chunks(cat, {}) if c.type == "requirement"]
    assert ids[0] == "cs-requirement-01" and ids[8] == "cs-requirement-09"
    assert ids[9] == "cs-requirement-10"


def test_ac6_gen_ed_chunk():
    g = by_id()["uw-gen-ed-requirements"]
    assert g.text == ("UW general education requirements:\n- Reasoning (RSN): 5 credits\n"
                      "- Natural Sciences (NSc): 20 credits\n"
                      "- Areas of Inquiry (any of A&H, SSc, NSc) (AoI): 15 credits\n"
                      "Total credits to graduate: 180")
    assert g.degrees == ("cs",)  # specs/major-choice.md: the credits differ per major
    assert g.type == "gen_ed"
    assert g.course_id is None
    assert g.title == "UW general education requirements"
    assert g.source == "https://example.edu/req"


def test_ac7_no_mutation_and_deterministic():
    cat, desc = mini_cat(), mini_desc()
    cat0, desc0 = copy.deepcopy(cat), copy.deepcopy(desc)
    a = make_structured_chunks(cat, desc)
    b = make_structured_chunks(cat, desc)
    assert cat == cat0 and desc == desc0
    assert a == b


def test_ac25_prereq_not_in_catalog():
    chunks = by_id()
    assert "math-126-card" not in chunks and "cse-143-card" not in chunks
    assert "MATH 126" in chunks["cse-311-card"].text
    known = {"CSE 121", "CSE 122", "CSE 311", "PHYS 121"}
    for c in chunks.values():
        if c.type == "course_card":
            ul = _line(c, "Unlocks")[len("Unlocks: "):]
            if ul != "None":
                assert set(ul.split(", ")) <= known
