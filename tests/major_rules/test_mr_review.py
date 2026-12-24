"""Cases for mistakes the first tests didn't notice (AC-1, AC-2, AC-5, AC-6, AC-7, AC-10, AC-16,
AC-17).

Courses have 5 credits and are offered every quarter, and max_credits is 5, unless stated."""
import pytest

from advisor.tools import Toolbox
from mr_helpers import (admission, all_of, c, cat, courses_by_term, credits_of, data, gen_ed,
                        major, n_of, plan, planned, quarters, slots, term_of, und_path, write)


def opens(p, quarter, path="und"):
    assert p.admission == {"path": path, "assumed": True, "opens": quarter}


# ---------------------------------------------------------------- AC-16: the last resort counts

@pytest.mark.parametrize("requirement", [
    n_of(2, "A 100", "B 100", "C 100"), credits_of(10, "A 100", "B 100", "C 100"),
], ids=["n_of", "credits"])
def test_ac16_a_last_resort_pick_counts_so_only_one_is_taken(requirement):
    courses = {"A 100": c(overlaps=["B 100", "C 100"]), "B 100": c(), "C 100": c()}
    p = plan(cat(courses, [requirement]), completed=["A 100"])
    assert planned(p) == ["B 100"]
    assert p.overlaps == (("B 100", "A 100"),)


# ---------------------------------------------------------------- AC-17: done_by == starts

@pytest.mark.parametrize("start,offered,completed,quarter", [
    ("AU2026", ["AU"], [], "AU2027"),           # finished AU2026: exactly the done_by quarter
    ("AU2026", ["WI"], [], "AU2028"),           # WI2027: one quarter too late for AU2027
    ("WI2027", ["WI"], [], "AU2028"),
    ("WI2027", ["SP"], [], "AU2028"),
    ("WI2027", ["AU"], [], "AU2028"),           # finished AU2027, the done_by of AU2028
    ("AU2027", ["AU"], [], "AU2028"),
    ("WI2028", ["WI"], [], "AU2029"),
    ("AU2026", ["AU"], ["PRE 101"], "AU2027"),  # finished before the start: done_by ignored
    ("WI2027", ["AU"], ["PRE 101"], "AU2027"),
])
def test_ac17_done_by_the_same_term_as_the_start_is_a_year_before(start, offered, completed,
                                                                  quarter):
    courses = {"PRE 101": c(offered=offered), "MAJ 301": c(majors_only=["hcde"])}
    und = und_path(all_of("PRE 101"), starts=[{"starts": "AU", "done_by": "AU"}])
    p = plan(major(courses, adm=admission(und)), start, completed=completed)
    assert term_of(p, "MAJ 301") == quarter
    opens(p, quarter)


# ---------------------------------------------------------------- starting points and paths

def with_points(path_requirement, requirements, courses, starts=None):
    """Starting point: P 101 (the default) or P 102."""
    point = {"id": "prog", "question": "Where?", "default": "P 101",
             "options": [{"course": "P 101", "label": "a", "done_by": []},
                         {"course": "P 102", "label": "b", "done_by": []}]}
    extra = {"starts": starts} if starts else {}
    und = und_path(path_requirement, **extra)
    return major(courses, requirements, adm=admission(und), starting_points=[point])


def test_ac6_path_is_finished_by_the_starting_point_course_not_a_later_option():
    courses = {"P 101": c(), "P 102": c([["P 101"]], offered=["SP"]),
               "MAJ 301": c(majors_only=["hcde"])}
    catalog = with_points(n_of(1, "P 101", "P 102"), [all_of("MAJ 301")], courses,
                          starts=[{"starts": "WI", "done_by": "AU"}])
    p = plan(catalog)
    assert courses_by_term(p) == [("AU2026", ["P 101"]), ("WI2027", ["MAJ 301"]),
                                  ("SP2027", ["P 102"])]
    opens(p, "WI2027")


def test_ac6_starting_point_courses_that_the_path_needs_come_first():
    """OTH 100 heads a longer chain, so it would go first if P 101 weren't admission work."""
    courses = {"P 101": c(), "P 102": c(recommended=[["P 101"]]),
               "OTH 100": c(),"OTH 200": c([["OTH 100"]]), "OTH 300": c([["OTH 200"]]),
               "MAJ 301": c(majors_only=["hcde"])}
    p = plan(with_points(all_of("P 102"), [all_of("OTH 300", "MAJ 301")], courses))
    assert courses_by_term(p)[:2] == [("AU2026", ["P 101"]), ("WI2027", ["P 102"])]
    opens(p, "AU2027")


def test_ac6_the_path_is_picked_after_the_starting_points():
    courses = {"X 100": c(), "P 101": c(), "P 102": c(recommended=[["P 101"]]),
               "MAJ 301": c(majors_only=["hcde"])}
    p = plan(with_points(n_of(1, "X 100", "P 102"), [all_of("MAJ 301")], courses))
    assert courses_by_term(p) == [("AU2026", ["P 101"]), ("WI2027", ["P 102"]),
                                  ("AU2027", ["MAJ 301"])]


def test_ac5_a_completed_majors_only_course_skips_the_paths_courses():
    courses = {"PRE 101": c(), "MAJ 301": c(majors_only=["hcde"]),
               "MAJ 302": c(majors_only=["hcde"])}
    p = plan(major(courses, [all_of("MAJ 301", "MAJ 302")],
                   adm=admission(und_path(all_of("PRE 101")))), completed=["MAJ 301"])
    assert courses_by_term(p) == [("AU2026", ["MAJ 302"])]
    opens(p, None)


# ---------------------------------------------------------------- path gen_ed slots

def test_ac6_two_path_slots_share_the_quarter_with_the_path_course():
    courses = {"PRE 101": c(), "MAJ 301": c(majors_only=["hcde"])}
    und = und_path(all_of("PRE 101"), gen_ed=["C"], starts=[{"starts": "WI", "done_by": "AU"}])
    p = plan(major(courses, adm=admission(und), gen_ed=gen_ed([("C", 10)])), max_credits=15)
    assert quarters(p)[0] == ("AU2026", ["PRE 101"], ["C", "C"])
    assert term_of(p, "MAJ 301") == "WI2027"
    opens(p, "WI2027")


def test_ac6_both_path_slots_go_before_another_course_that_wants_the_space():
    """After P 1 and two C slots AU2026 is full (15), so E 1 waits, although it fits without one."""
    courses = {"P 1": c(), "E 1": c(), "M 1": c(majors_only=["hcde"])}
    und = und_path(all_of("P 1"), gen_ed=["C"], starts=[{"starts": "WI", "done_by": "AU"}])
    p = plan(major(courses, [all_of("E 1", "M 1")], adm=admission(und),
                   gen_ed=gen_ed([("C", 10)])), max_credits=15)
    assert quarters(p) == [("AU2026", ["P 1"], ["C", "C"]), ("WI2027", ["E 1", "M 1"], [])]
    opens(p, "WI2027")


def test_ac6_a_path_slot_goes_first_even_if_its_category_is_listed_later():
    courses = {"PRE 101": c(), "MAJ 301": c(majors_only=["hcde"])}
    und = und_path(all_of("PRE 101"), gen_ed=["DIV"])
    p = plan(major(courses, adm=admission(und), gen_ed=gen_ed([("C", 15), ("DIV", 5)])))
    assert slots(p) == ["DIV", "C", "C", "C"]
    assert quarters(p)[:2] == [("AU2026", ["PRE 101"], []), ("WI2027", [], ["DIV"])]


# ---------------------------------------------------------------- AC-7: once per category

@pytest.mark.parametrize("need,completed,expected", [
    (10, ["R 101", "O 101"], []),
    (15, ["R 101", "O 101"], ["W"]),  # counting O 101 twice would give no slot
    (10, ["O 101"], ["W"]),
    (10, ["R 101"], ["W"]),
])
def test_ac7_each_course_counts_once_per_category(need, completed, expected):
    courses = {"R 101": c(gen_ed=["W"]), "O 101": c(gen_ed=["W"]), "Q 101": c()}
    catalog = cat(courses, [n_of(1, "R 101", "Q 101")],
                  gen_ed=gen_ed([("W", need)], can_count_twice=["W"]))
    assert slots(plan(catalog, completed=completed + ["Q 101"])) == expected


# ---------------------------------------------------------------- AC-1: what a choice costs

def test_ac1_cost_uses_the_prerequisite_that_would_really_be_taken():
    """X 100 would take B 101 (and B 100), because A 100 overlaps D 100. So Y 100 is cheaper."""
    courses = {"D 100": c(), "A 100": c(overlaps=["D 100"]), "B 100": c(),
               "B 101": c([["B 100"]]), "X 100": c([["A 100", "B 101"]]),
               "Q 100": c(), "Y 100": c([["Q 100"]])}
    p = plan(cat(courses, [n_of(1, "X 100", "Y 100")]), completed=["D 100"])
    assert planned(p) == ["Q 100", "Y 100"]


# ---------------------------------------------------------------- AC-10, AC-2: the tool

def pair(**more):
    """A 100 and B 100 overlap."""
    return {"A 100": c(overlaps=["B 100"]), "B 100": c(), **more}


def tool(tmp_path, content, **inp):
    inp = {"start": "AU2026", "graduate_by": "AU2029", "max_credits": 5,
           "total_credits_earned": None, **inp}
    result = Toolbox(catalog_path=write(tmp_path, content)).run("make_plan", inp)
    assert result.ok is True, result.content
    return result.content


def plan_courses(out):
    return sorted(x for q in out["plan"]["quarters"] for x in q["courses"])


def plan_slots(out):
    return [s for q in out["plan"]["quarters"] for s in q.get("slots", [])]


@pytest.mark.parametrize("order,skipped", [
    (("A 100", "B 100"), "B 100"), (("B 100", "A 100"), "A 100"),
])
def test_ac10_overlap_note_names_the_skipped_course_as_the_required_one(tmp_path, order, skipped):
    (note,) = tool(tmp_path, data(pair(), [all_of(*order)]))["notes"]
    kept = {"A 100": "B 100", "B 100": "A 100"}[skipped]
    assert note == (f"Say that {skipped} and {kept} overlap, that UW doesn't give full credit for "
                    f"both, and to check with an adviser whether they need {skipped}.")


def test_ac10_infeasible_with_options_has_the_overlap_note_once(tmp_path):
    content = data(pair(**{"C 100": c()}), [all_of("A 100", "B 100", "C 100")])
    out = tool(tmp_path, content, graduate_by="WI2027")
    assert out["feasible"] is False
    assert [o["plan"] is not None for o in out["options"]] == [True, True]
    notes = [n for n in out["notes"] if "A 100" in n and "B 100" in n]
    assert len(notes) == 1, out["notes"]
    assert notes[0] == ("Say that B 100 and A 100 overlap, that UW doesn't give full credit for "
                        "both, and to check with an adviser whether they need B 100.")


def test_ac2_tool_total_counts_overlapping_completed_courses_once(tmp_path):
    """UW gives 5 credits for A 100 and B 100, so a total of 5 is not too low."""
    content = data(pair(**{"C 100": c()}), [all_of("C 100")],
                   gen_ed=gen_ed([("DIV", 0)], total=20))
    out = tool(tmp_path, content, completed=["A 100", "B 100"], total_credits_earned=5)
    assert "ask_student" not in out, out
    assert out["feasible"] is True
    assert plan_courses(out) == ["C 100"]
    assert plan_slots(out) == ["ELECTIVE"] * 2


def test_ac2_tool_no_unused_credits_when_a_planned_course_does_not_count(tmp_path):
    """B 100 + C + D + 10 other = 25. A 100 is planned but adds nothing, and all 10 are used."""
    content = data(pair(**{"C 100": c(), "D 100": c()}), [all_of("A 100", "C 100", "D 100")],
                   gen_ed=gen_ed([("DIV", 0)], total=25))
    out = tool(tmp_path, content, completed=["B 100"], other_credits=10)
    assert plan_courses(out) == ["A 100", "C 100", "D 100"]
    assert plan_slots(out) == []
    assert out["facts"]["earned_credits"]["not_used_yet"] == 0, out["facts"]["earned_credits"]


def test_ac2_tool_included_area_credits_are_measured_against_counted_courses(tmp_path):
    """Only 5 NSc credits can be from the courses, so 5 of the 10 are extra: 40-5-20 = 15."""
    content = data(pair(**{"C 100": c()}), [all_of("C 100")],
                   gen_ed=gen_ed([("NSc", 20)], total=40))
    for cid in ("A 100", "B 100"):
        content["courses"][cid]["gen_ed"] = ["NSc"]
    out = tool(tmp_path, content, completed=["A 100", "B 100"], other_credits=20,
               area_credits=[{"area": "NSc", "credits": 10, "source": "included"}])
    assert plan_courses(out) == ["C 100"]
    assert plan_slots(out) == ["NSc", "NSc"]
    assert out["plan"]["total_credits"] == 15


# ---------------------------------------------------------------- AC-10: notes of the options

def test_ac10_options_that_open_in_different_quarters_each_have_their_admission_note(tmp_path):
    """Five courses don't fit AU2026-AU2027 at 5 credits without summer. At 10 without summer the
    three PRE courses are done in WI2027 and the major opens in SP2027; at 5 with summer they are
    done in SP2027 and it opens in SU2027."""
    courses = {"PRE 101": c(), "PRE 102": c(), "PRE 103": c(),
               "MAJ 301": c(majors_only=["hcde"]), "MAJ 302": c(majors_only=["hcde"])}
    starts = [{"starts": s, "done_by": d}
              for s, d in (("AU", "SU"), ("WI", "AU"), ("SP", "WI"), ("SU", "SP"))]
    und = und_path(all_of("PRE 101", "PRE 102", "PRE 103"), starts=starts)
    content = data(courses, [all_of("MAJ 301", "MAJ 302")], id="hcde", admission=admission(und))
    out = tool(tmp_path, content, admission="und", graduate_by="AU2027")

    assert out["feasible"] is False
    assert [(o["credit_limit"], o["include_summer"], o["plan"]["admission"]["opens"])
            for o in out["options"]] == [(10, False, "SP2027"), (5, True, "SU2027")]
    notes = [n for n in out["notes"] if "admitted" in n.lower()]
    assert len(notes) == 2, out["notes"]
    spring = [n for n in notes if "SP2027" in n or "Spring 2027" in n]
    summer = [n for n in notes if "SU2027" in n or "Summer 2027" in n]
    assert len(spring) == 1 and len(summer) == 1 and spring != summer, notes
