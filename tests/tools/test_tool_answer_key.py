"""AC-14: eval/tool_questions.jsonl answer key run through Toolbox on the real data."""
import json

import pytest

from advisor.tools import TOOL_NAMES
from tools_helpers import TOOL_KEY, call, load_catalog

ORIGINAL_IDS = {"fact-01", "fact-02", "fact-03", "fact-04", "fact-09",
                "fact-19", "fact-23", "fact-24", "fact-25"}
BASE_KEYS = {"id", "question", "category", "relevant", "must_mention"}
EXTRA_KEYS = {"expected_call", "answer_must_mention"}  # spec 3a format + spec 3b key


def load_items():
    items = []
    with open(TOOL_KEY, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                items.append(json.loads(line))
    return items


ITEMS = load_items()


def test_ac14_ids_unique_and_originals_kept():
    ids = [i["id"] for i in ITEMS]
    assert len(ids) == len(set(ids))
    assert ORIGINAL_IDS <= set(ids)


@pytest.mark.parametrize("item", ITEMS, ids=[i["id"] for i in ITEMS])
def test_ac14_item_shape(item):
    assert set(item) == BASE_KEYS | EXTRA_KEYS
    assert isinstance(item["answer_must_mention"], list) and item["answer_must_mention"]
    assert all(isinstance(m, str) and m for m in item["answer_must_mention"])
    assert isinstance(item["question"], str) and item["question"].strip()
    assert isinstance(item["must_mention"], list) and item["must_mention"]
    assert all(isinstance(m, str) and m for m in item["must_mention"])
    ec = item["expected_call"]
    assert set(ec) == {"name", "input"}
    assert ec["name"] in TOOL_NAMES
    assert ec["name"] != "search_knowledge"
    assert isinstance(ec["input"], dict)


@pytest.mark.parametrize("item", ITEMS, ids=[i["id"] for i in ITEMS])
def test_ac14_item_runs_and_mentions(tb, item):
    ec = item["expected_call"]
    res = call(tb, ec["name"], ec["input"])
    assert res.ok is True, res.content
    dumped = json.dumps(res.content, sort_keys=True)
    for m in item["must_mention"]:
        assert m in dumped, (item["id"], m)


def test_ac14_counts():
    assert len(ITEMS) >= 15
    names = [i["expected_call"]["name"] for i in ITEMS]
    assert names.count("get_course") >= 5
    assert names.count("get_unlocks") >= 4
    assert names.count("make_plan") >= 3


def test_ac14_at_least_five_items_use_lowercase_or_nospace_code():
    n = 0
    for i in ITEMS:
        ec = i["expected_call"]
        if ec["name"] in ("get_course", "get_unlocks"):
            cid = ec["input"]["course_id"]
            if cid != cid.upper() or " " not in cid.strip():
                n += 1
    assert n >= 5


def test_ac14_course_ids_exist_in_catalog_after_resolution(tb):
    cat = load_catalog()
    for i in ITEMS:
        ec = i["expected_call"]
        if ec["name"] in ("get_course", "get_unlocks"):
            res = call(tb, ec["name"], ec["input"])
            assert res.content["id"] in cat


def test_ac14_make_plan_items_use_real_ability():
    plans = [i for i in ITEMS if i["expected_call"]["name"] == "make_plan"]
    for i in plans:
        inp = i["expected_call"]["input"]
        assert {"start", "graduate_by"} <= set(inp)
