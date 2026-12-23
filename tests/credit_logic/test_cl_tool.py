"""Section 1 of specs/credit-logic-in-code.md: the tool input and AC-15, the errors."""
import copy
import re

import pytest

from cl_helpers import (CATEGORIES, FOUR, SIX, T2, call, check, item, planner_calls,
                        request)


def schema(tb):
    return next(s for s in tb.schemas() if s["name"] == "make_plan")


def props(tb):
    return schema(tb)["input_schema"]["properties"]


def flat(s):
    return " ".join(s.split()).replace("\u2019", "'").lower()


def variant(s, kind):
    """The branch of an "X or null" schema that has type X."""
    if "anyOf" in s:
        assert {"type": "null"} in s["anyOf"]
        return next(b for b in s["anyOf"] if b.get("type") == kind)
    assert sorted(s["type"]) == sorted([kind, "null"])
    return s


def test_contract_properties(tb):
    p, s = props(tb), schema(tb)["input_schema"]
    assert "completed_credits" not in p
    assert set(p) == {"start", "graduate_by", "completed", "max_credits", "include_summer",
                      "starting_points", "total_credits_earned", "area_credits",
                      "other_credits"}
    assert s["required"] == ["start", "graduate_by", "total_credits_earned"]
    assert s["additionalProperties"] is False


def test_contract_area_credits_schema(tb):
    items = variant(props(tb)["area_credits"], "array")["items"]
    assert items["type"] == "object" and items["additionalProperties"] is False
    assert sorted(items["required"]) == ["area", "credits", "source"]
    assert set(items["properties"]) == {"area", "credits", "source"}
    assert items["properties"]["area"]["enum"] == CATEGORIES
    assert items["properties"]["area"]["type"] == "string"
    assert items["properties"]["credits"]["type"] == "integer"
    assert sorted(items["properties"]["source"]["enum"]) == ["extra", "included", "unclear"]


def test_contract_area_credits_description(tb):
    d = flat(props(tb)["area_credits"]["description"])
    for pattern in (r"gen[- ]?ed|general[- ]education", r"only what|report only|only report",
                    r"\bincluded\b", r"from the (listed )?courses", r"of the credits",
                    r"\bextra\b", r"another|additional", r"on top", r"besides",
                    r"unused", r"\bunclear\b", r"anything else|otherwise|without any such words"):
        assert re.search(pattern, d), (pattern, d)


def test_contract_area_credits_description_example_is_under_included(tb):
    d = flat(props(tb)["area_credits"]["description"])
    example = "10 of the credits are in natural sciences"
    assert d.count(example) == 1, d
    # the last source named before the example is the one it illustrates
    before = re.findall(r"\b(included|extra|unclear)\b", d[:d.index(example)])
    assert before and before[-1] == "included", d


def test_contract_other_credits_schema_and_description(tb):
    p = props(tb)["other_credits"]
    variant(p, "integer")
    d = flat(p["description"])
    for pattern in (r"on top of", r"(listed )?courses",
                    r"no (overall )?total|without an? (overall )?total",
                    r"includ[^.;]{0,30}(extra )?area"):
        assert re.search(pattern, d), (pattern, d)


OLD_TOTAL_TEXT = (
    "Every credit the student says they have earned so far, including the courses in "
    "completed. Copy the number they gave, now or earlier in the conversation; don't add or "
    "subtract anything. null if they never gave a total.")


def test_contract_total_description_keeps_the_old_text_and_adds_two_points(tb):
    d = " ".join(props(tb)["total_credits_earned"]["description"].split())
    for sentence in re.split(r"(?<=\.)\s+", OLD_TOTAL_TEXT):
        assert sentence in d, sentence
    low = flat(d)
    assert re.search(r"(n't|not|never)\b[^.;]{0,40}per[- ]quarter", low), d
    assert re.search(r"follow[- ]?up", low), d
    assert re.search(r"same (total|number)|keep passing (it|that)\b", low), d


KEPT = [
    "Build a quarter-by-quarter course plan for the UW CS B.S.",
    "It needs a start quarter and a graduation quarter in the AU2026 format (AU, WI, SP or SU "
    "followed by a four-digit year).",
    "Returns the plan, or feasible=false with the courses that could not be scheduled.",
    "The result also has facts: the lowest credit limit that works with and without summer, "
    "the last quarter with named courses, the last quarter of the plan, the heaviest "
    "quarter's credits and the summers used.",
    "Optionally pass starting_points, an object mapping an id to the course the student "
    "starts in:",
]


def test_contract_tool_description(tb):
    d = " ".join(schema(tb)["description"].split())
    assert [s for s in KEPT if s not in d] == []
    for word in ("ask_student", "notes", "options"):
        assert word in d, word
    assert "completed_credits" not in d
    assert "credits already earned per gen-ed category." not in d
    assert "Don't include credits from courses already listed in completed" not in d


# ---------------------------------------------------------------- AC-15: errors

GOOD = item("SSc", 5, "extra")

BAD_AREAS = [
    {}, {"SSc": 5}, "SSc", 5, True, [5], ["SSc"], [None], [[]], [["SSc", 5, "extra"]],
    [{}],
    [{"credits": 5, "source": "extra"}], [{"area": "SSc", "source": "extra"}],
    [{"area": "SSc", "credits": 5}],
    [dict(GOOD, note="x")],
    [dict(GOOD, area="NOPE")], [dict(GOOD, area="ssc")], [dict(GOOD, area="TOTAL")],
    [dict(GOOD, area=None)], [dict(GOOD, area=["SSc"])], [dict(GOOD, area=5)],
    [dict(GOOD, source="maybe")], [dict(GOOD, source="Extra")], [dict(GOOD, source=None)],
    [dict(GOOD, source=["extra"])],
    [dict(GOOD, credits="5")], [dict(GOOD, credits=5.0)], [dict(GOOD, credits=True)],
    [dict(GOOD, credits=False)], [dict(GOOD, credits=None)],
    [dict(GOOD, credits=-1)], [dict(GOOD, credits=401)],
    [GOOD, dict(GOOD, credits=-1)],
]


def rejected(tb, inp):
    before = copy.deepcopy(inp)
    res, seen = planner_calls(lambda: tb.run("make_plan", inp))
    assert res.ok is False, res.content
    assert set(res.content) == {"error", "message"}
    assert res.content["error"] == "invalid_input", res.content
    assert isinstance(res.content["message"], str) and res.content["message"]
    assert seen == [], "the planner was called"
    assert inp == before


@pytest.mark.parametrize("bad", BAD_AREAS, ids=repr)
@pytest.mark.parametrize("total", [None, 60])
def test_ac15_bad_area_credits(tb, bad, total):
    rejected(tb, dict(request(FOUR, total), area_credits=bad))


@pytest.mark.parametrize("bad", ["5", "", 5.0, True, False, [5], {"TOTAL": 5}, -1, 401],
                         ids=repr)
def test_ac15_bad_other_credits(tb, bad):
    rejected(tb, dict(request(FOUR), other_credits=bad))


@pytest.mark.parametrize("total,other", [(60, 40), (60, 0), (0, 0), (18, 5)])
def test_ac15_other_credits_with_a_total(tb, total, other):
    rejected(tb, request(FOUR, total, other=other))


@pytest.mark.parametrize("value", [None, {}, {"SSc": 5}, {"TOTAL": 40}], ids=repr)
def test_ac15_completed_credits_is_an_unknown_field(tb, value):
    rejected(tb, dict(request(FOUR), completed_credits=value))


@pytest.mark.parametrize("bad", ["60", 60.0, True, False, [60], -1, 401], ids=repr)
def test_ac15_bad_total(tb, bad):
    rejected(tb, request(FOUR, bad))


def test_ac15_missing_total(tb):
    inp = request(FOUR)
    del inp["total_credits_earned"]
    rejected(tb, inp)


@pytest.mark.parametrize("inp", [
    request([], None, [("SSc", 0, "extra")]),
    request([], None, [("SSc", 400, "extra")]),
    request([], None, other=0),
    request([], None, other=400),
    request([], 400),
    request(SIX, None, other=None),
], ids=repr)
def test_ac15_the_edges_of_the_ranges_are_accepted(tb, inp):
    call(tb, inp)


# ---------------------------------------------------------------- AC-15: one area above 400

OVER_400 = {
    "same source": [("SSc", 200, "extra"), ("SSc", 201, "extra")],
    "same source, included": [("SSc", 400, "included"), ("SSc", 1, "included")],
    "same source, unclear": [("SSc", 400, "unclear"), ("SSc", 1, "unclear")],
    "extra and included": [("SSc", 200, "extra"), ("SSc", 201, "included")],
    "included and unclear": [("SSc", 200, "included"), ("SSc", 201, "unclear")],
    "three sources": [("SSc", 134, "extra"), ("SSc", 134, "included"), ("SSc", 133, "unclear")],
    "items apart": [("SSc", 200, "extra"), ("NSc", 5, "extra"), ("SSc", 201, "unclear")],
    "second area": [("NSc", 5, "extra"), ("SSc", 400, "extra"), ("SSc", 400, "extra")],
}


@pytest.mark.parametrize("areas", OVER_400.values(), ids=OVER_400.keys())
@pytest.mark.parametrize("completed,total", [([], None), (SIX, 60), (FOUR, 10)],
                         ids=["no total", "total", "total below the courses"])
def test_ac15_one_area_above_400_is_invalid(tb, areas, completed, total):
    inp = request(completed, total, areas)
    rejected(tb, inp)
    message = tb.run("make_plan", inp).content["message"]
    assert "area_credits" in message, message
    assert re.search(r"(?<!\d)400(?!\d)", message), message


@pytest.mark.parametrize("sources", [("extra", "extra"), ("included", "included"),
                                     ("unclear", "unclear"), ("extra", "included"),
                                     ("included", "unclear")], ids="+".join)
def test_ac15_one_area_exactly_400_in_two_items_is_accepted(tb, sources):
    areas = [("SSc", 200, sources[0]), ("SSc", 200, sources[1])]
    check(tb, request([], None, areas))


def test_ac15_two_areas_of_300_each_are_not_above_400(tb):
    areas = [("SSc", 300, "extra"), ("A&H", 300, "extra")]
    c, _ = check(tb, request([], None, areas))
    assert c["facts"]["earned_credits"]["total"] == 600
    # with a total, the answer is the T2 question and not an error
    assert call(tb, request([], 400, areas)) == {"ask_student": T2.format(400, 600)}
