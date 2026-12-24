"""Section 2, admission to the major: AC-3, AC-4, AC-5, AC-6, AC-17, AC-18, AC-19.

PRE courses lead to admission; MAJ courses are majors_only."""
import copy
import inspect

import pytest

from advisor.planner import InfeasiblePlanError, InputError, make_plan, parse_catalog
from mr_helpers import (admission, all_of, c, cat, courses_by_term, credits_of, gen_ed, major,
                        major_courses, major_data, n_of, plan, planned, quarters, term_of,
                        und_path)


def adm(p, path, assumed, opens):
    assert p.admission == {"path": path, "assumed": assumed, "opens": opens}


def one_course_major(starts, offered=("AU", "WI", "SP", "SU")):
    """One admission course, one majors_only course offered every quarter."""
    courses = {"PRE 101": c(offered=offered), "MAJ 301": c(majors_only=["hcde"])}
    und = und_path(all_of("PRE 101"), starts=[{"starts": s, "done_by": d} for s, d in starts])
    return major(courses, adm=admission(und))


# ---------------------------------------------------------------- contract

def test_contract_make_plan_has_optional_admission():
    assert inspect.signature(make_plan).parameters["admission"].default is None


def test_contract_none_is_the_default_path_and_assumed():
    catalog = major()
    adm(plan(catalog), "und", True, "AU2027")
    adm(plan(catalog, admission=None), "und", True, "AU2027")
    adm(plan(catalog, admission="und"), "und", False, "AU2027")


def test_contract_degree_without_admission_has_none():
    p = plan(cat({"A 100": c()}, [all_of("A 100")]))
    assert p.admission is None


# ---------------------------------------------------------------- AC-3: the example table

def test_ac3_undeclared_finishing_in_spring_starts_in_autumn():
    p = plan(major())
    assert courses_by_term(p) == [("AU2026", ["PRE 101"]), ("WI2027", ["PRE 102"]),
                                  ("SP2027", ["PRE 103"]), ("AU2027", ["MAJ 301"])]
    adm(p, "und", True, "AU2027")


def test_ac3_other_student_finishing_in_winter_starts_in_autumn():
    p = plan(major(adm=admission(und_path(all_of("PRE 102")))), admission="oth")
    assert courses_by_term(p) == [("AU2026", ["PRE 101"]), ("WI2027", ["PRE 102"]),
                                  ("AU2027", ["MAJ 301"])]
    adm(p, "oth", False, "AU2027")


def test_ac3_other_student_finishing_in_spring_waits_a_year():
    p = plan(major(), admission="oth")
    assert courses_by_term(p) == [("AU2026", ["PRE 101"]), ("WI2027", ["PRE 102"]),
                                  ("SP2027", ["PRE 103"]), ("AU2028", ["MAJ 301"])]
    adm(p, "oth", False, "AU2028")


# ---------------------------------------------------------------- AC-4: a start every quarter

PREVIOUS = [("AU", "SU"), ("WI", "AU"), ("SP", "WI"), ("SU", "SP")]


@pytest.mark.parametrize("offered,summer,opens,major_term", [
    (["AU"], False, "WI2027", "WI2027"),
    (["WI"], False, "SP2027", "SP2027"),
    (["SP"], True, "SU2027", "SU2027"),
    # Literal reading: `opens` is a calendar quarter, so it can be a summer that is left out.
    (["SP"], False, "SU2027", "AU2027"),
    (["SU"], True, "AU2027", "AU2027"),
])
def test_ac4_opens_in_the_next_quarter(offered, summer, opens, major_term):
    p = plan(one_course_major(PREVIOUS, offered), include_summer=summer)
    assert term_of(p, "MAJ 301") == major_term
    adm(p, "und", True, opens)


@pytest.mark.parametrize("offered,opens", [
    (["AU"], "SP2027"),  # WI2027 wants SU2026
    (["WI"], "SU2027"),  # SP2027 wants AU2026
])
def test_ac4_done_by_two_quarters_ahead(offered, opens):
    starts = [("AU", "SP"), ("WI", "SU"), ("SP", "AU"), ("SU", "WI")]
    p = plan(one_course_major(starts, offered), include_summer=True)
    assert term_of(p, "MAJ 301") == opens
    adm(p, "und", True, opens)


@pytest.mark.parametrize("starts", [[("AU", "SP"), ("WI", "AU")], [("WI", "AU"), ("AU", "SP")]],
                         ids=["au_first", "wi_first"])
@pytest.mark.parametrize("offered,opens", [(["AU"], "WI2027"), (["WI"], "AU2027"),
                                           (["SP"], "AU2027")])
def test_ac4_two_starts_a_year_in_any_order(starts, offered, opens):
    p = plan(one_course_major(starts, offered))
    assert term_of(p, "MAJ 301") == opens
    adm(p, "und", True, opens)


# ---------------------------------------------------------------- AC-17: done_by boundaries

@pytest.mark.parametrize("done_by,offered,summer,opens", [
    ("SP", ["SP"], False, "AU2027"),  # exactly in the done_by quarter
    ("SP", ["SP"], True, "AU2027"),
    ("SP", ["SU"], True, "AU2028"),   # one quarter later, with summer
    ("SP", ["AU"], False, "AU2027"),  # AU2026 is well before SP2027
    ("WI", ["WI"], False, "AU2027"),
    ("WI", ["SP"], False, "AU2028"),
    ("SU", ["SU"], True, "AU2027"),
])
def test_ac17_finishing_around_done_by(done_by, offered, summer, opens):
    p = plan(one_course_major([("AU", done_by)], offered), include_summer=summer)
    assert term_of(p, "MAJ 301") == opens
    adm(p, "und", True, opens)


def test_ac17_one_quarter_after_done_by_without_summer():
    """PRE is done in AU2027, the first quarter after SP2027 that the course is offered in."""
    courses = {"PRE 101": c(offered=["AU"]), "PRE 102": c([["PRE 101"]], offered=["AU"]),
               "MAJ 301": c(majors_only=["hcde"])}
    p = plan(major(courses, adm=admission(und_path(all_of("PRE 102")))))
    assert term_of(p, "PRE 102") == "AU2027"
    assert term_of(p, "MAJ 301") == "AU2028"
    adm(p, "und", True, "AU2028")


@pytest.mark.parametrize("start,summer,opens", [
    ("AU2026", False, "AU2027"),
    ("WI2027", False, "AU2027"),
    ("SP2027", False, "AU2027"),
    ("SU2027", True, "AU2027"),
    ("AU2027", False, "AU2028"),  # opens after the plan's start, never in it
])
@pytest.mark.parametrize("path", ["und", "oth"])
def test_ac17_finished_before_the_start(path, start, summer, opens):
    """done_by is ignored: for "oth" it has already passed at a SP2027 start."""
    p = plan(major(), start, "AU2029", completed=["PRE 101", "PRE 102", "PRE 103"],
             admission=path, include_summer=summer)
    assert courses_by_term(p) == [(opens, ["MAJ 301"])]
    adm(p, path, False, opens)


@pytest.mark.parametrize("start,summer,opens", [
    ("AU2026", False, "WI2027"), ("WI2027", False, "SP2027"), ("SP2027", True, "SU2027"),
    ("SU2027", True, "AU2027"),
])
def test_ac17_finished_before_each_start_term_with_quarterly_starts(start, summer, opens):
    p = plan(one_course_major(PREVIOUS), start, "AU2029", completed=["PRE 101"],
             include_summer=summer)
    assert courses_by_term(p) == [(opens, ["MAJ 301"])]
    adm(p, "und", True, opens)


def test_ac17_empty_requirements_are_finished_at_the_start():
    p = plan(major({"MAJ 301": c(majors_only=["hcde"])}, adm=admission(und_path())))
    assert courses_by_term(p) == [("AU2027", ["MAJ 301"])]
    adm(p, "und", True, "AU2027")


def test_ac17_opens_is_given_even_without_majors_only_courses():
    p = plan(major(requirements=[all_of("PRE 101")]))
    adm(p, "und", True, "AU2027")


# ---------------------------------------------------------------- gen_ed slots of a path

def slot_major(path_codes):
    courses = {"PRE 101": c(), "MAJ 301": c(majors_only=["hcde"]), "GEN 100": c(gen_ed=["C"])}
    extra = {} if path_codes is None else {"gen_ed": path_codes}
    und = und_path(all_of("PRE 101"), starts=[{"starts": "WI", "done_by": "AU"},
                                              {"starts": "AU", "done_by": "SP"}], **extra)
    return major(courses, adm=admission(und), gen_ed=gen_ed([("C", 5), ("DIV", 0)]))


def test_ac3_without_a_path_gen_ed_the_slot_does_not_delay():
    p = plan(slot_major(None))
    assert quarters(p) == [("AU2026", ["PRE 101"], []), ("WI2027", ["MAJ 301"], []),
                           ("SP2027", [], ["C"])]
    adm(p, "und", True, "WI2027")


def test_ac3_ac6_a_path_gen_ed_slot_delays_admission():
    p = plan(slot_major(["C"]))
    assert quarters(p)[:2] == [("AU2026", ["PRE 101"], []), ("WI2027", [], ["C"])]
    assert term_of(p, "MAJ 301") == "AU2027"
    adm(p, "und", True, "AU2027")


def test_ac3_a_completed_course_fills_the_path_gen_ed():
    p = plan(slot_major(["C"]), completed=["GEN 100"])
    assert quarters(p) == [("AU2026", ["PRE 101"], []), ("WI2027", ["MAJ 301"], [])]
    adm(p, "und", True, "WI2027")


# ---------------------------------------------------------------- AC-6: admission work comes first

def priority_major():
    courses = {"PRE 100": c(), "PRE 101": c([["PRE 100"]]),
               "OTH 100": c(), "OTH 200": c([["OTH 100"]]), "OTH 300": c([["OTH 200"]]),
               "MAJ 301": c(majors_only=["hcde"])}
    return major(courses, [all_of("OTH 300", "MAJ 301")],
                 adm=admission(und_path(all_of("PRE 101"), gen_ed=["C"])),
                 gen_ed=gen_ed([("C", 5), ("DIV", 5)]))


def test_ac6_courses_prerequisites_then_path_slots_then_the_rest():
    p = plan(priority_major())
    assert quarters(p) == [
        ("AU2026", ["PRE 100"], []), ("WI2027", ["PRE 101"], []), ("SP2027", [], ["C"]),
        ("AU2027", ["OTH 100"], []), ("WI2028", ["OTH 200"], []), ("SP2028", ["MAJ 301"], []),
        ("AU2028", ["OTH 300"], []), ("WI2029", [], ["DIV"]),
    ]
    adm(p, "und", True, "AU2027")


def test_ac6_path_slot_beats_another_course_in_the_same_quarter():
    p = plan(priority_major(), max_credits=10)
    assert quarters(p) == [
        ("AU2026", ["PRE 100"], ["C"]), ("WI2027", ["OTH 100", "PRE 101"], []),
        ("SP2027", ["OTH 200"], ["DIV"]), ("AU2027", ["MAJ 301", "OTH 300"], []),
    ]


@pytest.mark.parametrize("requirement", [
    n_of(1, "PRE 2", "PRE 3"), credits_of(5, "PRE 2", "PRE 3"),
], ids=["n_of", "credits"])
def test_ac6_path_requirements_are_picked_first_and_count_for_the_degree(requirement):
    # The path allows PRE 2 or 3; the degree's "PRE 1 or 2" is then already met by PRE 2.
    courses = {"PRE 1": c(), "PRE 2": c(), "PRE 3": c()}
    p = plan(major(courses, [n_of(1, "PRE 1", "PRE 2")], adm=admission(und_path(requirement))))
    assert planned(p) == ["PRE 2"]


def test_ac6_admitted_path_adds_no_admission_courses():
    p = plan(major(), admission="in")
    assert courses_by_term(p) == [("AU2026", ["MAJ 301"])]


# ---------------------------------------------------------------- AC-5: already admitted

def admitted_major():
    courses = {"PRE 101": c(),
               "MAJ 301": c([["PRE 101"]], majors_only=["cs", "hcde"], offered=["WI", "SP"]),
               "MAJ 302": c([["MAJ 301"]], majors_only=["hcde"])}
    return major(courses, [all_of("MAJ 302")], adm=admission(und_path(all_of("PRE 101"))))


def test_ac5_admitted_takes_majors_only_as_soon_as_offered_and_ready():
    p = plan(admitted_major(), admission="in")
    assert courses_by_term(p) == [("AU2026", ["PRE 101"]), ("WI2027", ["MAJ 301"]),
                                  ("SP2027", ["MAJ 302"])]
    adm(p, "in", False, None)


def test_ac5_admitted_as_the_default_path():
    p = plan(major(adm=admission(default="in")))
    assert courses_by_term(p) == [("AU2026", ["MAJ 301"])]
    adm(p, "in", True, None)


@pytest.mark.parametrize("path", [None, "und", "oth"])
def test_ac5_a_completed_majors_only_course_means_no_waiting(path):
    p = plan(admitted_major(), completed=["PRE 101", "MAJ 301"], admission=path)
    assert courses_by_term(p) == [("AU2026", ["MAJ 302"])]
    adm(p, path or "und", path is None, None)


def test_ac5_another_majors_course_does_not_admit():
    courses = dict(major_courses(), **{"ZZZ 300": c(majors_only=["cs"])})
    p = plan(major(courses), completed=["ZZZ 300", "PRE 101", "PRE 102", "PRE 103"])
    assert term_of(p, "MAJ 301") == "AU2027"


@pytest.mark.parametrize("degree_id", [{"id": "hcde"}, {}], ids=["other_id", "no_id"])
def test_ac5_a_degree_without_that_id_never_plans_the_course(degree_id):
    courses = {"CSX 200": c(majors_only=["cs"]), "GEN 200": c(),
               "X 100": c([["CSX 200", "GEN 200"]])}
    p = plan(cat(courses, [all_of("X 100")], **degree_id))
    assert planned(p) == ["GEN 200", "X 100"]


def test_ac5_prerequisite_group_offers_own_majors_only_course():
    courses = {"MAJ 200": c(majors_only=["hcde"]), "GEN 200": c(),
               "X 100": c([["MAJ 200", "GEN 200"]])}
    p = plan(major(courses, [all_of("X 100")], adm=admission(und_path())), admission="in")
    assert planned(p) == ["MAJ 200", "X 100"]


# ---------------------------------------------------------------- AC-18: never in time

def infeasible(catalog, start, end, **kw):
    with pytest.raises(InfeasiblePlanError) as e:
        plan(catalog, start, end, **kw)
    return e.value


def test_ac18_admission_courses_do_not_fit():
    e = infeasible(major(), "AU2026", "WI2027")
    assert e.unscheduled == ("MAJ 301", "PRE 103")


def test_ac18_finished_in_the_last_quarter_the_major_opens_too_late():
    assert infeasible(major(), "AU2026", "SP2027").unscheduled == ("MAJ 301",)


def test_ac18_missed_done_by_pushes_past_graduation():
    assert infeasible(major(), "AU2026", "SP2028", admission="oth").unscheduled == ("MAJ 301",)
    assert term_of(plan(major(), "AU2026", "AU2028", admission="oth"), "MAJ 301") == "AU2028"


def test_ac18_a_course_that_is_never_offered_in_the_window():
    catalog = one_course_major([("AU", "SP")], ["SU"])
    assert infeasible(catalog, "AU2026", "AU2029").unscheduled == ("MAJ 301", "PRE 101")


def test_ac18_a_path_slot_that_never_fits():
    courses = {"PRE 101": c(credits=4), "MAJ 301": c(credits=4, majors_only=["hcde"])}
    catalog = major(courses, adm=admission(und_path(all_of("PRE 101"), gen_ed=["C"])),
                    gen_ed=gen_ed([("C", 5)]))
    e = infeasible(catalog, "AU2026", "AU2029", max_credits=4)
    assert e.unscheduled == ("MAJ 301",)
    assert e.unscheduled_slots == ("C",)


# ---------------------------------------------------------------- AC-13 (planner), AC-19

@pytest.mark.parametrize("bad", ["nope", "", "UND", 5, ["und"]], ids=repr)
def test_ac13_unknown_admission_is_an_input_error(bad):
    with pytest.raises(InputError):
        plan(major(), admission=bad)


def test_ac13_admission_for_a_degree_without_it():
    with pytest.raises(InputError):
        plan(cat({"A 100": c()}, [all_of("A 100")], id="hcde"), admission="in")


def test_ac19_admission_plans_are_repeatable_and_inputs_untouched():
    content = major_data()
    before = copy.deepcopy(content)
    catalog = parse_catalog(content)
    assert plan(catalog, admission="oth") == plan(catalog, admission="oth")
    assert plan(catalog) == plan(parse_catalog(content))
    assert content == before
