"""AC-1, AC-2, AC-29, AC-24, AC-25 and contract basics (ToolResult, construction)."""
import copy
import dataclasses
import json
import os
import re

import pytest

from advisor.planner import CatalogError
from advisor.tools import TOOL_NAMES, Toolbox, ToolResult
from tools_helpers import (CATALOG, DESCRIPTIONS, FakeRetriever, call, expect_err,
                           load_catalog, mini_data, patch_chunkstore, write_json)

EXPECTED_PROPS = {
    "get_course": ({"course_id": "string"}, {"course_id"}),
    "get_unlocks": ({"course_id": "string"}, {"course_id"}),
    "make_plan": ({"start": "string", "graduate_by": "string", "completed": "array",
                   "max_credits": "integer", "include_summer": "boolean",
                   "completed_credits": None, "starting_points": None,
                   "total_credits_earned": None},
                  {"start", "graduate_by", "total_credits_earned"}),
    "search_knowledge": ({"query": "string"}, {"query"}),
}

MENTIONS = {
    "get_course": ["prerequisite", "credit", "offered"],
    "get_unlocks": ["direct"],
    "make_plan": ["AU2026"],
    "search_knowledge": ["admission", "requirement", "polic"],
}


def test_ac1_tool_names_constant():
    assert TOOL_NAMES == ("get_course", "get_unlocks", "make_plan", "search_knowledge")
    assert isinstance(TOOL_NAMES, tuple)


def test_ac1_schemas_shape_and_order(tb):
    schemas = tb.schemas()
    assert isinstance(schemas, list) and len(schemas) == 4
    assert [s["name"] for s in schemas] == list(TOOL_NAMES)
    for s in schemas:
        assert isinstance(s, dict)
        assert set(s) == {"name", "description", "input_schema"}


@pytest.mark.parametrize("name", TOOL_NAMES)
def test_ac1_schema_properties_and_required(tb, name):
    s = {x["name"]: x for x in tb.schemas()}[name]["input_schema"]
    props, required = EXPECTED_PROPS[name]
    assert s["type"] == "object"
    assert s["additionalProperties"] is False
    assert set(s["properties"]) == set(props)
    assert len(s["required"]) == len(set(s["required"]))
    assert set(s["required"]) == required
    for p, t in props.items():
        if t is not None:
            assert s["properties"][p]["type"] == t, p


def test_ac1_make_plan_completed_items_are_strings(tb):
    s = {x["name"]: x for x in tb.schemas()}["make_plan"]["input_schema"]
    assert s["properties"]["completed"]["items"]["type"] == "string"


def test_ac1_schemas_json_serializable(tb):
    json.dumps(tb.schemas(), allow_nan=False)


@pytest.mark.parametrize("name", TOOL_NAMES)
def test_ac2_descriptions_mention_required_words(tb, name):
    d = {x["name"]: x for x in tb.schemas()}[name]["description"]
    assert isinstance(d, str) and d.strip()
    for word in MENTIONS[name]:
        assert word.lower() in d.lower(), (name, word)


def test_ac29_schemas_returns_fresh_deep_copy(tb):
    baseline = copy.deepcopy(tb.schemas())
    a = tb.schemas()
    a.append({"junk": 1})
    a[0]["name"] = "hacked"
    a[0]["input_schema"]["properties"]["course_id"]["type"] = "number"
    a[2]["input_schema"]["required"].append("zzz")
    del a[3]["input_schema"]["properties"]["query"]
    a.pop(1)
    b = tb.schemas()
    assert b == baseline
    assert tb.schemas() is not b


def test_ac29_toolbox_instances_do_not_share_schema_state():
    t1, t2 = Toolbox(), Toolbox()
    t1.schemas()[0]["name"] = "hacked"
    assert t2.schemas()[0]["name"] == "get_course"


# ------------------------------------------------------------------ ToolResult

def test_toolresult_is_frozen_dataclass():
    assert dataclasses.is_dataclass(ToolResult)
    r = ToolResult(ok=True, content={"a": 1})
    assert r.ok is True and r.content == {"a": 1}
    with pytest.raises(dataclasses.FrozenInstanceError):
        r.ok = False
    assert [f.name for f in dataclasses.fields(ToolResult)][:2] == ["ok", "content"]


# ------------------------------------------------------------------ construction

def test_ac24_missing_catalog_raises_catalog_error(tmp_path):
    with pytest.raises(CatalogError):
        Toolbox(catalog_path=tmp_path / "nope.json")


def test_ac24_invalid_json_catalog_raises(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text("{not json", encoding="utf-8")
    with pytest.raises(CatalogError):
        Toolbox(catalog_path=p)


def test_ac24_catalog_rejected_by_parse_catalog_raises(tmp_path):
    p = write_json(tmp_path / "c.json", {"courses": "nope", "degree": {}})
    with pytest.raises(CatalogError):
        Toolbox(catalog_path=p)


def test_ac24_missing_descriptions_file_raises(tmp_path):
    cat = write_json(tmp_path / "c.json", mini_data())
    with pytest.raises(CatalogError):
        Toolbox(catalog_path=cat, descriptions_path=tmp_path / "missing.json")


def test_ac24_invalid_json_descriptions_raises(tmp_path):
    cat = write_json(tmp_path / "c.json", mini_data())
    d = tmp_path / "d.json"
    d.write_text("[[[", encoding="utf-8")
    with pytest.raises(CatalogError):
        Toolbox(catalog_path=cat, descriptions_path=d)


@pytest.mark.parametrize("bad", [
    [],
    "text",
    {"CSE 142": "just a string"},
    {"CSE 142": {"description": "x"}},
    {"CSE 142": {"source": "x"}},
    {"CSE 142": {"description": 5, "source": "x"}},
    {"CSE 142": {"description": "x", "source": None}},
    {"CSE 142": ["x", "y"]},
])
def test_ac24_descriptions_wrong_shape_raises(tmp_path, bad):
    cat = write_json(tmp_path / "c.json", mini_data())
    d = write_json(tmp_path / "d.json", bad)
    with pytest.raises(CatalogError):
        Toolbox(catalog_path=cat, descriptions_path=d)


def test_construction_accepts_str_and_pathlike(tmp_path):
    cat = write_json(tmp_path / "c.json", mini_data())
    d = write_json(tmp_path / "d.json", {})
    for c, dd in ((str(cat), str(d)), (cat, d)):
        t = Toolbox(catalog_path=c, descriptions_path=dd)
        assert call(t, "get_course", {"course_id": "CSE 142"}).ok is True


def test_construction_reads_files_eagerly(tmp_path):
    cat = write_json(tmp_path / "c.json", mini_data())
    d = write_json(tmp_path / "d.json", {"CSE 142": {"description": "Hello.", "source": "https://x.edu"}})
    t = Toolbox(catalog_path=cat, descriptions_path=d)
    cat.unlink()
    d.unlink()
    res = call(t, "get_course", {"course_id": "CSE 142"})
    assert res.ok and res.content["description"] == "Hello."


def test_default_paths_do_not_depend_on_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    t = Toolbox()
    assert call(t, "get_course", {"course_id": "CSE 332"}).content["id"] == "CSE 332"


def test_ac25_default_construction_does_not_touch_knowledge_base(tmp_path, monkeypatch):
    missing = tmp_path / "no_such_kb"
    monkeypatch.setenv("ADVISOR_KB_DB", str(missing))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    created = patch_chunkstore(monkeypatch)
    t = Toolbox()
    assert isinstance(t, Toolbox)
    assert created == []
    assert not missing.exists()
    assert len(t.schemas()) == 4


def test_construction_with_retriever_does_not_call_it(tmp_path):
    fake = FakeRetriever()
    Toolbox(retriever=fake)
    assert fake.calls == []


def test_importing_package_does_not_import_api_module():
    """Spec: the package must not import advisor.api (checked in a fresh interpreter)."""
    import subprocess
    import sys
    code = ("import sys; import advisor.tools; "
            "sys.exit(1 if 'advisor.api' in sys.modules else 0)")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       cwd=str(CATALOG.parents[1]))
    assert r.returncode == 0, r.stderr


def test_ac2_get_unlocks_description_says_not_whole_chain(tb):
    d = {x["name"]: x for x in tb.schemas()}["get_unlocks"]["description"].lower()
    assert "direct" in d
    assert re.search(r"\b(not|no|never|doesn't|does not)\b[^.]*\bchain\b", d)
    # self-check: a wrong description must not satisfy the pattern
    assert not re.search(r"\b(not|no|never|doesn't|does not)\b[^.]*\bchain\b",
                         "lists the direct unlocks and the whole chain.")


def _plan_props(tb):
    return {x["name"]: x for x in tb.schemas()}["make_plan"]["input_schema"]["properties"]


def test_ac1_make_plan_completed_is_array_of_strings(tb):
    c = _plan_props(tb)["completed"]
    assert c["type"] == "array"
    assert c["items"] == {"type": "string"} or c["items"]["type"] == "string"


def test_ac1_make_plan_scalar_types(tb):
    p = _plan_props(tb)
    assert p["max_credits"]["type"] == "integer"
    assert p["include_summer"]["type"] == "boolean"


def test_ac1_make_plan_completed_credits_is_object_of_integers_or_null(tb):
    cc = _plan_props(tb)["completed_credits"]
    if "type" in cc:
        assert sorted(cc["type"]) == ["null", "object"]
        assert cc["additionalProperties"] == {"type": "integer"}
    else:  # equivalent anyOf form
        branches = cc["anyOf"]
        assert len(branches) == 2
        obj = [b for b in branches if b.get("type") == "object"]
        nul = [b for b in branches if b.get("type") == "null"]
        assert len(obj) == 1 and len(nul) == 1
        assert obj[0]["additionalProperties"] == {"type": "integer"}
