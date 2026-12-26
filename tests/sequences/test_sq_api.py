"""AC-14: POST /plan, GET /majors, the chat tool make_plan; and the search card of section 2."""
import copy
import json

import pytest
from fastapi.testclient import TestClient

from advisor.api import create_app
from advisor.knowledge.chunks import make_structured_chunks
from advisor.tools import Toolbox
from sq_helpers import (GENERAL, all_of, asked, choices, courses, data, opt, seq, two_questions,
                        write)

BODY = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18}
TOOL = dict(BODY, total_credits_earned=None)
FIT = {"feasible", "plan"}
NOFIT = {"feasible", "message", "unscheduled", "unscheduled_slots"}
TIGHT = {"start": "AU2026", "graduate_by": "AU2026", "max_credits": 5}
CARD = "Complete one whole sequence. Courses from different sequences can't be combined."
OWN_CARD = "A course can count for only one of these requirements."


def chem():
    content = two_questions()
    del content["degree"]["starting_points"]
    return content


def two_asked():
    return data(courses("A 1", "B 1", "D 1", "E 1"), [
        asked("math", ["m", "n"], opt("a", "A 1", choice="m"), opt("b", "B 1", choice="n")),
        all_of("E 1"),
        asked("physics", ["p", "q"], opt("c", "D 1", choice="p"), opt("d", "E 1", choice="q"))])


def unasked():
    return data(courses("A 1", "B 1"), [seq("s", opt("a", "A 1"), opt("b", "B 1"))])


def none():
    return data(courses("A 1"), [all_of("A 1")])


@pytest.fixture
def client(tmp_path):
    def make(content, name="cat.json"):
        return TestClient(create_app(write(tmp_path, content, name)),
                          raise_server_exceptions=False)
    return make


@pytest.fixture
def box(tmp_path):
    def make(content):
        return Toolbox(catalog_path=write(tmp_path, content, "tool.json"))
    return make


def entry(choice, option, assumed, sid="chemistry"):
    return {"id": sid, "choice": choice, "option": option, "label": f"Label {option}",
            "assumed": assumed}


def body_courses(body):
    return sorted(x for q in body["plan"]["quarters"] for x in q["courses"])


def post(c, body):
    r = c.post("/plan", json=body)
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- POST /plan

# (completed, sequences, the entry)
STATES = {
    "new": ([], None, entry("full", "full-regular", True)),
    "empty_object": ([], {}, entry("full", "full-regular", True)),
    "chosen_default": ([], {"chemistry": "full"}, entry("full", "full-regular", False)),
    "chosen_middle": ([], {"chemistry": "middle"}, entry("middle", "middle-regular", False)),
    "chosen_short": ([], {"chemistry": "short"}, entry("short", "short", False)),
    "continued_short": (["CHEM 120"], None, entry("short", "short", True)),
    "continued_accelerated": (["CHEM 143"], {"chemistry": "full"},
                              entry("full", "full-accelerated", False)),
    "honors_stays_full": (["CHEM 145"], None, entry("full", "full-honors", True)),
    "accelerated_stays_full": (["CHEM 143"], None, entry("full", "full-accelerated", True)),
    "opened_to_short": (["CHEM 220"], None, entry("short", "short", True)),
    "opened_to_middle": (["CHEM 223"], None, entry("middle", "middle-regular", True)),
    "both_kinds": (["CHEM 145", "CHEM 223"], None, entry("middle", "middle-honors", True)),
    "choice_over_courses": (["CHEM 120"], {"chemistry": "middle"},
                            entry("middle", "middle-regular", False)),
}


@pytest.mark.parametrize("name", STATES)
def test_ac14_plan_body_has_sequences(client, name):
    done, sequences, expected = STATES[name]
    request = dict(BODY, completed=done)
    if sequences is not None:
        request["sequences"] = sequences
    body = post(client(chem()), request)
    assert set(body) == FIT | {"sequences"}
    assert body["sequences"] == [expected]


def test_ac14_explicit_null_is_the_same_as_omitted(client):
    c = client(chem())
    assert post(c, dict(BODY, sequences=None)) == post(c, BODY)


def test_ac14_a_choice_changes_the_plan(client):
    body = post(client(chem()), dict(BODY, sequences={"chemistry": "short"}))
    assert body_courses(body) == sorted([*GENERAL["short"], "MATH 124"])


def test_ac14_infeasible_body_has_sequences(client):
    body = post(client(chem()), dict(TIGHT, sequences={"chemistry": "short"}))
    assert set(body) == NOFIT | {"sequences"}
    assert body["feasible"] is False
    assert body["sequences"] == [entry("short", "short", False)]


def test_ac14_two_questions_in_catalog_order_and_answered_separately(client):
    c = client(two_asked())
    assert post(c, BODY)["sequences"] == [
        entry("m", "a", True, "math"), entry("p", "c", True, "physics")]
    body = post(c, dict(BODY, sequences={"physics": "q"}))
    assert body["sequences"] == [entry("m", "a", True, "math"), entry("q", "d", False, "physics")]
    assert body_courses(body) == ["A 1", "E 1"]


def test_ac14_only_sequences_with_a_question_are_listed(client):
    """AMBIGUOUS: the list's entries have a `choice`, so sequences without a question are taken to
    be left out."""
    content = two_asked()
    content["degree"]["requirements"].append(seq("t", opt("g", "A 1"), opt("h", "B 1")))
    assert [s["id"] for s in post(client(content), BODY)["sequences"]] == ["math", "physics"]


@pytest.mark.parametrize("content", [unasked(), none()], ids=["no_question", "no_sequence"])
def test_ac14_other_majors_bodies_stay_as_they_are(client, content):
    c = client(content)
    assert set(post(c, BODY)) == FIT
    assert set(post(c, dict(BODY, sequences=None))) == FIT
    assert set(post(c, dict(BODY, sequences={}))) == FIT


def test_ac14_other_majors_infeasible_body_stays(client):
    content = data(courses("A 1", "B 1"), [all_of("A 1", "B 1")])
    assert set(post(client(content), TIGHT)) == NOFIT


BAD = [[], "full", 5, True, ["chemistry"], {"chemistry": None}, {"chemistry": 5},
       {"chemistry": True}, {"chemistry": ["full"]}, {"chemistry": "nope"}, {"chemistry": ""},
       {"chemistry": "full-regular"}, {"nope": "full"}]


def assert_invalid(response):
    assert response.status_code == 422, response.text
    body = response.json()
    assert set(body) == {"error", "message"}
    assert body["error"] == "invalid_input" and body["message"]


@pytest.mark.parametrize("value", BAD, ids=repr)
def test_ac14_bad_value_is_422(client, value):
    assert_invalid(client(chem()).post("/plan", json=dict(BODY, sequences=value)))


@pytest.mark.parametrize("content", [unasked(), none()], ids=["no_question", "no_sequence"])
def test_ac14_a_choice_for_a_major_without_a_question_is_422(client, content):
    assert_invalid(client(content).post("/plan", json=dict(BODY, sequences={"s": "a"})))


# ---------------------------------------------------------------- GET /majors

def majors_of(c):
    r = c.get("/majors")
    assert r.status_code == 200, r.text
    return r.json()["majors"]


def test_ac14_majors_lists_the_questions_and_choices(client):
    (major,) = majors_of(client(chem()))
    assert major["sequences"] == [{"id": "chemistry",
                                   "question": "Which chemistry sequence do you want?",
                                   "choices": choices("full", "middle", "short")}]


def test_ac14_majors_two_questions_in_order(client):
    (major,) = majors_of(client(two_asked()))
    assert major["sequences"] == [
        {"id": "math", "question": "Which math?", "choices": choices("m", "n")},
        {"id": "physics", "question": "Which physics?", "choices": choices("p", "q")}]


@pytest.mark.parametrize("content", [unasked(), none()], ids=["no_question", "no_sequence"])
def test_ac14_majors_without_a_question_have_an_empty_list(client, content):
    (major,) = majors_of(client(content))
    assert major["sequences"] == []


def test_ac14_two_majors_each_with_its_own(tmp_path):
    first, second = chem(), none()
    first["degree"].update(id="one", short="One")
    second["degree"].update(id="two", short="Two")
    c = TestClient(create_app([write(tmp_path, first, "one.json"),
                               write(tmp_path, second, "two.json")]),
                   raise_server_exceptions=False)
    a, b = majors_of(c)
    assert [s["id"] for s in a["sequences"]] == ["chemistry"] and b["sequences"] == []
    assert "sequences" in post(c, dict(BODY, major="one"))
    assert "sequences" not in post(c, dict(BODY, major="two"))
    assert_invalid(c.post("/plan", json=dict(BODY, major="two",
                                             sequences={"chemistry": "short"})))


# ---------------------------------------------------------------- the chat tool

def call(tb, inp):
    before = copy.deepcopy(inp)
    result = tb.run("make_plan", inp)
    assert inp == before
    json.dumps(result.content, allow_nan=False)
    return result


def ok(tb, inp):
    result = call(tb, inp)
    assert result.ok is True, result.content
    return result.content


def schema(tb):
    return next(s for s in tb.schemas() if s["name"] == "make_plan")["input_schema"]


@pytest.mark.parametrize("name", STATES)
def test_ac14_tool_result_has_sequences(box, name):
    done, sequences, expected = STATES[name]
    inp = dict(TOOL, completed=done)
    if sequences is not None:
        inp["sequences"] = sequences
    assert ok(box(chem()), inp)["sequences"] == [expected]


def test_ac14_tool_plans_the_chosen_set(box):
    content = ok(box(chem()), dict(TOOL, sequences={"chemistry": "middle"}))
    assert body_courses(content) == sorted([*GENERAL["middle"], "MATH 124"])


def test_ac14_tool_null_is_the_same_as_omitted(box):
    tb = box(chem())
    assert ok(tb, dict(TOOL, sequences=None)) == ok(tb, TOOL)


def test_ac14_tool_infeasible_result_has_sequences(box):
    content = ok(box(chem()), dict(TOOL, **TIGHT, sequences={"chemistry": "short"}))
    assert content["feasible"] is False
    assert content["sequences"] == [entry("short", "short", False)]


@pytest.mark.parametrize("value", BAD, ids=repr)
def test_ac14_tool_bad_value(box, value):
    result = call(box(chem()), dict(TOOL, sequences=value))
    assert result.ok is False, result.content
    assert set(result.content) == {"error", "message"}
    assert result.content["error"] == "invalid_input"


def test_ac14_tool_field_for_a_major_with_a_question(box):
    s = schema(box(chem()))
    assert "sequences" in s["properties"] and "sequences" not in s.get("required", [])
    text = json.dumps(s["properties"]["sequences"])
    assert '"object"' in text and '"null"' in text


@pytest.mark.parametrize("content", [unasked(), none()], ids=["no_question", "no_sequence"])
def test_ac14_tool_without_a_question(box, content):
    tb = box(content)
    assert "sequences" not in schema(tb)["properties"]
    assert set(ok(tb, TOOL)) == {"feasible", "plan", "facts", "notes"}
    result = call(tb, dict(TOOL, sequences={"s": "a"}))
    assert result.ok is False and result.content["error"] == "invalid_input"


# ---------------------------------------------------------------- the search card (section 2)

def cards(own):
    content = data(courses("A 1", "A 2", "A 3", "B 1"), [
        seq("chemistry", opt("a", "A 1", ["A 2", "A 3"]), opt("b", "B 1"), own=own),
        all_of("B 1")])
    content["gen_ed"] = {"slot_credits": 1, "total_credits": 1, "categories": [
        {"code": "SSc", "name": "Social Sciences", "credits": 1}]}
    content["source"] = {"urls": ["https://www.washington.edu/x"], "fetched": "2026-01-01"}
    return [ch for ch in make_structured_chunks(content, {}) if ch.type == "requirement"]


@pytest.mark.parametrize("own", [True, False])
def test_contract_card_of_a_sequence(own):
    card, other = cards(own)
    assert "Chemistry" in card.title
    assert card.text.count(CARD) == 1
    assert card.text.rstrip().endswith(OWN_CARD) is own
    assert CARD not in other.text
    # each option's courses are listed with its own label
    first, second = card.text.index("Label a"), card.text.index("Label b")
    assert first < second
    assert "A 1" in card.text[first:second] and "A 2 or A 3" in card.text[first:second]
    assert "B 1" in card.text[second:]
