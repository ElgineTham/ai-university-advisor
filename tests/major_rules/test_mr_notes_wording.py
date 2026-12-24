"""Section 5 of specs/planner-major-rules.md, exact texts: the overlap notes of the make_plan tool
(AC-10) and what get_course adds for overlaps and majors_only."""
import pytest

from advisor.tools import Toolbox
from mr_helpers import all_of, c, data, write


def completed_note(x, y):
    return (f"Say that {x} and {y} overlap, that UW doesn't give full credit for both, "
            "and that the plan counts only one.")


def planned_note(x, y):
    return (f"Say that {x} and {y} overlap, that UW doesn't give full credit for both, "
            f"and to check with an adviser whether they need {x}.")


def make_plan(tmp_path, content, **inp):
    inp = {"start": "AU2026", "graduate_by": "AU2029", "max_credits": 5,
           "total_credits_earned": None, **inp}
    res = Toolbox(catalog_path=write(tmp_path, content)).run("make_plan", inp)
    assert res.ok is True, res.content
    return res.content


def overlap_notes(out):
    return sorted(n for n in out["notes"] if "overlap" in n.lower())


def two_pairs():
    return {"A 100": c(overlaps=["B 100"]), "B 100": c(),
            "C 100": c(overlaps=["D 100"]), "D 100": c()}


# ---------------------------------------------------------------- make_plan notes

def test_ac10_both_completed_exact_text(tmp_path):
    content = data({**two_pairs(), "E 100": c()}, [all_of("E 100")])
    out = make_plan(tmp_path, content, completed=["A 100", "B 100"])
    assert out["plan"]["overlaps"] == [{"course": "B 100", "with": "A 100"}]
    assert overlap_notes(out) == [completed_note("B 100", "A 100")]


def test_ac10_required_course_overlapping_a_completed_one_exact_text(tmp_path):
    content = data(two_pairs(), [all_of("C 100")])
    out = make_plan(tmp_path, content, completed=["D 100"])
    assert out["plan"]["overlaps"] == [{"course": "C 100", "with": "D 100"}]
    assert overlap_notes(out) == [planned_note("C 100", "D 100")]


def test_ac10_two_required_courses_that_overlap_exact_text(tmp_path):
    out = make_plan(tmp_path, data(two_pairs(), [all_of("A 100", "B 100")]))
    assert overlap_notes(out) == [planned_note("B 100", "A 100")]


def test_ac10_both_kinds_in_one_plan(tmp_path):
    content = data(two_pairs(), [all_of("C 100")])
    out = make_plan(tmp_path, content, completed=["A 100", "B 100", "D 100"])
    assert overlap_notes(out) == sorted([completed_note("B 100", "A 100"),
                                         planned_note("C 100", "D 100")])


@pytest.mark.parametrize("completed,required,expected", [
    ([], ("A 100", "B 100", "E 100"), planned_note("B 100", "A 100")),
    (["A 100"], ("B 100", "E 100", "F 100"), planned_note("B 100", "A 100")),
    (["A 100", "B 100"], ("E 100", "F 100", "G 100"), completed_note("B 100", "A 100")),
], ids=["both planned", "one completed", "both completed"])
def test_ac10_infeasible_with_options_gives_the_note_once(tmp_path, completed, required,
                                                          expected):
    courses = {**two_pairs(), "E 100": c(), "F 100": c(), "G 100": c()}
    out = make_plan(tmp_path, data(courses, [all_of(*required)]), completed=completed,
                    graduate_by="WI2027")
    assert out["feasible"] is False
    assert len([o for o in out["options"] if o["plan"] is not None]) == 2, out["options"]
    assert overlap_notes(out) == [expected]


# ---------------------------------------------------------------- get_course

NEW_KEYS = ("overlaps", "credit_note", "majors_only", "majors_note")


def course_box(tmp_path):
    courses = {"A 100": c(overlaps=["B 100"]), "B 100": c(),
               "D 100": c(), "E 100": c(), "F 100": c(overlaps=["D 100", "E 100"]),
               "G 100": c(), "H 100": c(overlaps=["G 100"]), "I 100": c(overlaps=["G 100"]),
               "J 100": c(overlaps=["G 100"]),
               "M 100": c(majors_only=["hcde"]), "N 100": c(majors_only=["hcde", "info"]),
               "O 100": c(majors_only=["info"], overlaps=["P 100"]), "P 100": c(),
               "Z 100": c(overlaps=[])}
    return Toolbox(catalog_path=write(tmp_path, data(courses, [all_of("Z 100")])))


def new_keys(tb, cid):
    res = tb.run("get_course", {"course_id": cid})
    assert res.ok is True, res.content
    return {k: res.content[k] for k in NEW_KEYS if k in res.content}


def credit(others):
    return f"UW doesn't give full credit for both this course and {others}."


def only(majors):
    return f"Only students admitted to {majors} can take this course."


@pytest.mark.parametrize("cid,others,text", [
    ("A 100", ["B 100"], "B 100"),
    ("B 100", ["A 100"], "A 100"),
    ("F 100", ["D 100", "E 100"], "D 100 or E 100"),
    ("G 100", ["H 100", "I 100", "J 100"], "H 100, I 100 or J 100"),
])
def test_contract_get_course_credit_note(tmp_path, cid, others, text):
    assert new_keys(course_box(tmp_path), cid) == {"overlaps": others, "credit_note": credit(text)}


@pytest.mark.parametrize("cid,ids,text", [
    ("M 100", ["hcde"], "HCDE"),
    ("N 100", ["hcde", "info"], "HCDE or INFO"),
])
def test_contract_get_course_majors(tmp_path, cid, ids, text):
    assert new_keys(course_box(tmp_path), cid) == {"majors_only": ids, "majors_note": only(text)}


def test_contract_get_course_with_overlaps_and_majors(tmp_path):
    assert new_keys(course_box(tmp_path), "O 100") == {
        "overlaps": ["P 100"], "credit_note": credit("P 100"),
        "majors_only": ["info"], "majors_note": only("INFO")}


def test_contract_get_course_has_no_new_keys_when_they_do_not_apply(tmp_path):
    assert new_keys(course_box(tmp_path), "Z 100") == {}


# ---------------------------------------------------------------- get_course, real data

@pytest.mark.parametrize("cid,expected", [
    ("HCDE 302", {"majors_only": ["hcde"], "majors_note": only("HCDE")}),
    # CHEM 120 and CSE 373 came with HCDE's courses (specs/hcde-data.md section 3), so they
    # are not in the planner spec's 20 pairs.
    ("CHEM 142", {"overlaps": ["CHEM 120", "CHEM 143", "CHEM 145"],
                  "credit_note": credit("CHEM 120, CHEM 143 or CHEM 145")}),
    ("CSE 332", {"overlaps": ["CSE 373"], "credit_note": credit("CSE 373")}),
    ("CSE 311", {}),
])
def test_contract_get_course_real_data(cid, expected):
    assert new_keys(Toolbox(), cid) == expected
