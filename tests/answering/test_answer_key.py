"""AC-15: the answer key eval/questions.jsonl is valid and meets the contract's coverage rules."""
import re
from collections import Counter

import pytest

from advisor.knowledge.evaluate import load_gold

from answering_helpers import ANSWER_KEY, REAL_MANIFEST, read_jsonl

STRUCTURED_TYPES = {"course_card", "requirement", "gen_ed"}

# A course code: letters then 3 digits, with or without a space ("CSE 311", "cse311", "MATH126").
ANY_CODE = re.compile(r"\b[A-Za-z]{2,6} ?\d{3}\b")


@pytest.fixture(scope="module")
def gold():
    return load_gold(ANSWER_KEY)


@pytest.fixture(scope="module")
def manifest():
    rows = read_jsonl(REAL_MANIFEST)
    return {r["id"]: r for r in rows}


def test_ac15_file_exists_and_loads(gold):
    assert ANSWER_KEY.is_file()
    assert len(gold) >= 35


def test_ac15_category_counts(gold):
    c = Counter(g.category for g in gold)
    assert c["fact"] >= 10
    assert c["prose"] >= 15
    assert c["refuse"] >= 6
    assert set(c) <= {"fact", "prose", "refuse"}


def test_ac15_ids_unique_and_questions_unique(gold):
    ids = [g.id for g in gold]
    assert len(ids) == len(set(ids))
    qs = [g.question.strip().lower() for g in gold]
    assert len(qs) == len(set(qs))


def test_ac15_every_relevant_id_exists_with_the_right_type(gold, manifest):
    for g in gold:
        if g.category == "refuse":
            assert g.relevant == ()
            continue
        assert g.relevant, g.id
        assert len(set(g.relevant)) == len(g.relevant), f"{g.id}: duplicate relevant ids"
        for cid in g.relevant:
            assert cid in manifest, f"{g.id}: {cid} not in manifest"
            t = manifest[cid]["type"]
            if g.category == "fact":
                assert t in STRUCTURED_TYPES, f"{g.id}: {cid} has type {t}"
            else:
                assert t == "prose", f"{g.id}: {cid} has type {t}"


def test_ac15_must_mention_is_in_a_relevant_chunk(gold, manifest):
    for g in gold:
        if g.category == "refuse":
            assert g.must_mention == ()
            continue
        texts = [manifest[cid]["text"].lower() for cid in g.relevant]
        for phrase in g.must_mention:
            assert phrase.strip() == phrase and phrase, f"{g.id}: bad phrase {phrase!r}"
            assert any(phrase.lower() in t for t in texts), \
                f"{g.id}: {phrase!r} not found in {g.relevant}"


def test_ac15_answerable_items_have_at_least_one_must_mention(gold):
    for g in gold:
        if g.category != "refuse":
            assert g.must_mention, f"{g.id} has no must_mention"


def test_ac15_at_least_ten_answerable_questions_name_no_course_code(gold):
    n = sum(1 for g in gold if g.category != "refuse" and not ANY_CODE.search(g.question))
    assert n >= 10


COURSE_CODE = re.compile(r"(?i)\b([a-z]{2,6})\s*-?\s*(\d{3})\b")


def test_ac15_no_named_course_card_lookups(gold):
    """Course-fact lookups for a named course belong to the tools spec."""
    bad = []
    for g in gold:
        if g.category not in ("fact", "prose"):
            continue
        for m in COURSE_CODE.finditer(g.question):
            card = f"{m.group(1).lower()}-{m.group(2)}-card"
            if card in g.relevant:
                bad.append((g.id, card))
    assert not bad, bad


def course_code_regex(course_id):
    """Regex for a course code as a student might type it: 'E E 271', 'ee271', 'CHEM E 476',
    'cse-311'. Optional spaces inside the dept; spaces/hyphens before the number."""
    dept, num = course_id.rsplit(" ", 1)
    dept_letters = dept.replace(" ", "")
    dept_pat = r"\s*".join(re.escape(ch) for ch in dept_letters)
    return re.compile(r"(?<![A-Za-z0-9])" + dept_pat + r"[\s\-]*" + re.escape(num) + r"(?!\d)",
                      re.IGNORECASE)


@pytest.mark.parametrize("course_id,question,expected", [
    ("E E 271", "what does E E 271 cover", True),
    ("E E 271", "what does ee271 cover", True),
    ("E E 271", "what does EE-271 cover", True),
    ("CHEM E 476", "tell me about CHEM E 476", True),
    ("CHEM E 476", "tell me about chem e476", True),
    ("CSE 311", "prereqs for cse311?", True),
    ("CSE 311", "prereqs for CSE-311?", True),
    ("CSE 311", "prereqs for CSE 3110?", False),
    ("CSE 311", "what is discrete math", False),
    ("E E 271", "free 271 widgets", False),
    ("CSE 311", "CSE 312 logic", False),
])
def test_ac15_course_code_regex_helper(course_id, question, expected):
    assert bool(course_code_regex(course_id).search(question)) is expected


def test_ac15_no_named_course_card_lookups_via_manifest_course_id(gold, manifest):
    """For every relevant course_card, the question must not contain that course's own code."""
    bad = []
    for g in gold:
        if g.category not in ("fact", "prose"):
            continue
        for cid in g.relevant:
            row = manifest[cid]
            if row["type"] != "course_card" or not row.get("course_id"):
                continue
            if course_code_regex(row["course_id"]).search(g.question):
                bad.append((g.id, row["course_id"], g.question))
    assert not bad, bad


def test_ac15_tool_questions_file_is_well_formed_if_present():
    import json
    from pathlib import Path
    p = Path(ANSWER_KEY).with_name("tool_questions.jsonl")
    if not p.exists():
        pytest.skip("optional file")
    for line in p.read_text().splitlines():
        if line.strip():
            assert set(json.loads(line)) == {"id", "question", "category", "relevant", "must_mention"}


def test_ac15_refuse_items_cover_the_required_topics(gold):
    text = " ".join(g.question.lower() for g in gold if g.category == "refuse")
    groups = {
        "personal records": ["gpa", "transcript", "hold"],
        "adviser actions": ["add code", "petition", "exception"],
        "out of corpus": ["housing", "dining"],
    }
    for name, words in groups.items():
        for w in words:
            assert w in text, f"no refuse question mentions {w!r} ({name})"


def test_ac15_manifest_sanity(manifest):
    assert len(manifest) >= 1
    types = {r["type"] for r in manifest.values()}
    assert "prose" in types and "course_card" in types
