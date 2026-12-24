"""Section 3 "Gen-ed names" (AC-26): Major.area_names, plan_table(names=), the advisor prompt
and the chat's plan table. A category with `accepts` keeps the name from its degree file."""
import copy
import importlib

import pytest

from orch_helpers import FakeStream

from mc_helpers import (AOI_NAME, CS_NAMES, CS_PATH, HCDE_PATH, PLAN_INPUT, MajorClaude, client,
                        load_major_of, majors_mod, mini, raw, recorded, use_claude)

BEFORE = recorded("before_prompts.json")


def plan_table(*args, **kw):
    return importlib.import_module("advisor.plan_table").plan_table(*args, **kw)


def accepted(path):
    return {c["code"]: c["name"] for c in raw(path)["gen_ed"]["categories"] if c.get("accepts")}


# ---------------------------------------------------------------- Major.area_names

def test_contract_hcde_area_names_are_the_categories_with_accepts():
    names = load_major_of(HCDE_PATH).area_names
    assert names == accepted(HCDE_PATH)
    assert names["AoI"] == AOI_NAME


def test_contract_cs_area_names_are_empty():
    assert load_major_of(CS_PATH).area_names == {}


def test_contract_area_names_of_a_made_up_catalog():
    data = mini()
    data["gen_ed"] = {"slot_credits": 5, "total_credits": 15, "categories": [
        {"code": "A&H", "name": "Own A&H name", "credits": 5},
        {"code": "SSc", "name": "Own SSc name", "credits": 5},
        {"code": "AoI", "name": "Zz Breadth", "credits": 5, "accepts": ["A&H", "SSc"]}]}
    before = repr(data)
    assert majors_mod().load_major(data).area_names == {"AoI": "Zz Breadth"}
    assert repr(data) == before
    assert majors_mod().load_major(mini()).area_names == {}


# ---------------------------------------------------------------- plan_table

PLAN = {"degree_name": "X", "ignored_completed": [], "total_credits": 25, "quarters": [
    {"term": "AU2026", "courses": ["CSE 121"],
     "slots": ["AoI", "W", "AoI", "ELECTIVE", "XYZ"], "credits": 25}]}


def row(cells):
    return ("| Quarter | Courses | Credits |\n|---|---|---|\n"
            f"| Autumn 2026 | CSE 121, {cells} | 25 |\n| **Total** | | **25** [1] |")


FIXED = row("2 Areas of Inquiry (AoI) courses, 1 Writing (W) course, 1 free elective, "
            "1 XYZ course")


@pytest.mark.parametrize("args", [(), (None,), ({},)], ids=["omitted", "none", "empty"])
def test_contract_plan_table_without_names_is_as_before(args):
    assert plan_table(PLAN, 1, *args) == FIXED


def test_contract_plan_table_names_replace_the_fixed_name():
    plan, names = copy.deepcopy(PLAN), {"AoI": AOI_NAME}
    want = row(f"2 {AOI_NAME} (AoI) courses, 1 Writing (W) course, 1 free elective, "
               "1 XYZ course")
    assert plan_table(plan, 1, names) == want
    assert plan_table(plan, 1, names=names) == want
    assert plan == PLAN and names == {"AoI": AOI_NAME}
    assert plan_table(PLAN, 1) == FIXED  # nothing is remembered for the next call


# ---------------------------------------------------------------- what the app sends and shows

def ask_for_plan(monkeypatch, mid):
    """One /ask where Claude calls make_plan and writes only the plan's marker."""
    class Marker(MajorClaude):
        def _stream(self, **kw):
            self._record("write", kw)
            return FakeStream(["{{PLAN_1}}"])

    claude = Marker(calls=[("make_plan", PLAN_INPUT)])
    use_claude(monkeypatch, claude)
    r = client().post("/ask", json={"question": "q", "major": mid})
    assert r.status_code == 200, r.text
    ((_, got),) = claude.tool_results()
    return claude, got["make_plan"]["plan"], r.json()["answer"]


def test_contract_hcde_advisor_prompt_uses_the_degree_files_name(monkeypatch):
    claude, _, _ = ask_for_plan(monkeypatch, "hcde")
    assert claude.of("gather")
    for kw in claude.of("gather"):
        assert f"{AOI_NAME} (AoI)" in kw["system"]
        assert "Areas of Inquiry (AoI)" not in kw["system"]
        for item in ("English Composition (C)", "Writing (W)", "Arts and Humanities (A&H)",
                     "Social Sciences (SSc)", "Diversity (DIV)"):
            assert item in kw["system"], item


def test_contract_hcde_writing_prompt_uses_the_same_name(monkeypatch):
    """Claude writes the reply from this prompt, which holds the same list of names."""
    claude, _, _ = ask_for_plan(monkeypatch, "hcde")
    (kw,) = claude.of("write")
    system = kw["system"]
    assert (f"{AOI_NAME} (AoI)" in system, "Areas of Inquiry (AoI)" in system) == (True, False)


def test_contract_cs_advisor_prompt_keeps_the_fixed_name(monkeypatch):
    claude, _, _ = ask_for_plan(monkeypatch, "cs")
    assert claude.of("gather")
    for kw in claude.of("gather"):
        assert kw["system"] == BEFORE["ADVISOR_PROMPT"]


def slots_of(plan):
    return {c for q in plan["quarters"] for c in q["slots"]}


def test_ac26_hcde_chat_table_shows_the_degree_files_name(monkeypatch):
    _, plan, answer = ask_for_plan(monkeypatch, "hcde")
    assert "AoI" in slots_of(plan), "the plan has no AoI slot, so this would prove nothing"
    table = answer.strip()
    assert table == plan_table(plan, 1, accepted(HCDE_PATH))
    assert f"{AOI_NAME} (AoI)" in table
    assert "Areas of Inquiry" not in table


def test_ac26_cs_chat_table_is_as_before(monkeypatch):
    _, plan, answer = ask_for_plan(monkeypatch, "cs")
    assert slots_of(plan) & {"AoI", "W", "A&H", "SSc"}
    assert answer.strip() == plan_table(plan, 1)
    assert AOI_NAME not in answer


def test_ac26_cs_names_are_the_same_as_before():
    assert [c["name"] for c in raw(CS_PATH)["gen_ed"]["categories"]] == CS_NAMES
