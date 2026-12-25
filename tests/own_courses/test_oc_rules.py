"""specs/own-courses.md: AC-1 to AC-9 and AC-17 to AC-21. Every expected plan is worked out by
hand from section 3."""
import copy
import json
import os
import random
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

import advisor
from advisor.planner import make_plan, parse_catalog
from oc_brute import problems
from oc_helpers import (P, all_of, c, courses, credits_of, data, n_of, planned, planned_in,
                        relabel, run, span, unlabeled)


def pair(a_own=True, b_own=True, reverse=False, count=5):
    """A is "1 of P1, P2", B is "1 of P1, P3"."""
    reqs = [n_of(1, P(1, 2), a_own, name="A"), n_of(1, P(1, 3), b_own, name="B")]
    return data(courses(count), reqs[::-1] if reverse else reqs)


# ---------------------------------------------------------------- AC-1, AC-2

def test_ac1_without_labels_one_course():
    assert planned_in(pair(None, None)) == P(1)


def test_ac1_both_labeled_two_different_courses():
    assert planned_in(pair()) == P(1, 3)


def test_ac1_both_labeled_other_order():
    assert planned_in(pair(reverse=True)) == P(1, 2)


@pytest.mark.parametrize("a_own,b_own", [(True, None), (None, True), (True, False), (False, True),
                                         (False, False)])
def test_ac2_fewer_than_two_labels_share_the_course(a_own, b_own):
    assert planned_in(pair(a_own, b_own)) == P(1)


# ---------------------------------------------------------------- AC-3, AC-4

@pytest.mark.parametrize("reverse", [False, True])
def test_ac3_completed_courses_cover_both(reverse):
    assert run(pair(reverse=reverse), P(1, 2)).quarters == ()


@pytest.mark.parametrize("order", [(0, 1, 2), (2, 1, 0), (1, 0, 2), (1, 2, 0)])
def test_ac3_completed_courses_are_moved_along_a_chain(order):
    """C can only take P1, so P1 must leave the other requirements."""
    reqs = [n_of(1, P(1, 2), True), n_of(1, P(1, 3), True), n_of(1, P(1), True)]
    content = data(courses(5), [reqs[i] for i in order])
    assert run(content, P(1, 2, 3)).quarters == ()


@pytest.mark.parametrize("reverse", [False, True])
def test_ac3_completed_courses_are_moved_between_types(reverse):
    """The 6-credit course must go to the credits requirement, though n_of lists it first."""
    content_courses = {"P 1": c(3), "P 2": c(6), "P 3": c(3)}
    reqs = [n_of(1, P(2, 1), True), credits_of(6, P(2, 1), True)]
    content = data(content_courses, reqs[::-1] if reverse else reqs)
    assert run(content, P(1, 2)).quarters == ()


@pytest.mark.parametrize("reverse,done,added", [
    (False, P(2), P(1)), (False, P(3), P(1)),
])
def test_ac4_exactly_one_course_is_added(reverse, done, added):
    assert planned_in(pair(reverse=reverse), done) == added


@pytest.mark.parametrize("reverse", [False, True])
def test_ac4_completed_course_on_both_lists_one_course_is_added(reverse):
    """P1 can go to A (then P3 is added) or to B (then P2). Both ways add one course, and the
    spec only says "the first in a fixed order"."""
    assert planned_in(pair(reverse=reverse), P(1)) in (P(2), P(3))


# ---------------------------------------------------------------- AC-5, AC-6, AC-7

def physics(credits=3, own=True, reverse=False, extra=()):
    reqs = [n_of(3, span(1, 5), own, name="A"), credits_of(6, span(1, 8), own, name="B")]
    return data(courses(8, credits), (reqs[::-1] if reverse else reqs) + list(extra))


@pytest.mark.parametrize("reverse", [False, True])
def test_ac5_physics_case_five_courses_15_credits(reverse):
    plan = run(physics(reverse=reverse))
    assert planned(plan) == span(1, 5)
    assert plan.total_credits == 15


def test_ac5_physics_case_without_labels_three_courses():
    plan = run(physics(own=None))
    assert planned(plan) == span(1, 3)
    assert plan.total_credits == 9


def test_ac5_with_4_credit_courses_b_gets_two_of_its_own():
    plan = run(physics(4))
    assert planned(plan) == span(1, 5)
    assert plan.total_credits == 20


def test_ac5_with_2_credit_courses_b_gets_three_of_its_own():
    plan = run(physics(2))
    assert planned(plan) == span(1, 6)
    assert plan.total_credits == 12


@pytest.mark.parametrize("done,added", [
    (span(1, 3), P(4, 5)),
    (P(6, 7), span(1, 3)),
    (P(6), P(1, 2, 3, 4)),
    (span(1, 6), []),
    (P(1, 2, 3, 6, 7), []),
])
def test_ac5_completed_courses_are_shared_out(done, added):
    assert planned_in(physics(), done) == added


@pytest.mark.parametrize("reverse", [False, True])
def test_ac6_labeled_all_of_keeps_its_course(reverse):
    reqs = [all_of(P(1), True), n_of(1, P(1, 2), True)]
    content = data(courses(3), reqs[::-1] if reverse else reqs)
    assert planned_in(content) == P(1, 2)
    assert planned_in(content, P(1)) == P(2)
    assert planned_in(content, P(2)) == P(1)
    assert planned_in(content, P(1, 2)) == []


def test_ac6_all_of_keeps_the_course_even_if_another_then_gets_nothing():
    content = data(courses(3), [n_of(1, P(1), True), all_of(P(1), True), n_of(1, P(2), True)])
    assert planned_in(content) == P(1, 2)


@pytest.mark.parametrize("position", [0, 1, 2])
def test_ac7_unlabeled_credits_requirement_adds_nothing(position):
    content = physics()
    content["degree"]["requirements"].insert(position, credits_of(12, span(1, 8)))
    plan = run(content)
    assert planned(plan) == span(1, 5)
    assert plan.total_credits == 15


# ---------------------------------------------------------------- AC-8, "every course is available"

def with_prereq(*reqs):
    content = courses(4)
    content["P 9"] = c(prereqs=[["P 1"]])
    return data(content, [all_of(P(9)), *reqs])


def test_ac8_prerequisite_counts_for_a_labeled_requirement():
    assert planned_in(with_prereq(n_of(1, P(2, 1), True))) == P(1, 9)


def test_ac8_prerequisite_counts_once_among_labeled_requirements():
    content = with_prereq(n_of(1, P(2, 1), True), n_of(1, P(3, 1), True))
    assert planned_in(content) == P(1, 3, 9)


def test_ac8_prerequisite_needed_by_another_labeled_requirement():
    content = with_prereq(n_of(1, P(1), True), n_of(1, P(1, 2), True))
    assert planned_in(content) == P(1, 2, 9)


def test_ac8_prerequisite_of_a_labeled_pick_counts_for_another_labeled_one():
    content = courses(3)
    content["P 9"] = c(prereqs=[["P 1"]])
    content = data(content, [n_of(1, P(9), True), n_of(1, P(2, 1), True)])
    assert planned_in(content) == P(1, 9)


def test_contract_starting_point_course_counts_for_a_labeled_requirement():
    point = {"id": "s", "question": "Q?", "default": "P 1",
             "options": [{"course": "P 1", "label": "a", "done_by": []},
                         {"course": "P 2", "label": "b", "done_by": []}]}
    content = courses(4)
    content["P 2"]["recommended"] = [["P 1"]]
    content = data(content, [n_of(1, P(3, 2), True), n_of(1, P(4, 1), True)],
                   starting_points=[point])
    assert planned_in(content) == P(1, 2)


def test_contract_admission_course_counts_for_a_labeled_requirement():
    admission = {"question": "In?", "default": "new", "paths": [
        {"id": "in", "label": "Yes"},
        {"id": "new", "label": "No", "requirements": [all_of(P(1))],
         "starts": [{"starts": "AU", "done_by": "SP"}]}]}
    content = data(courses(4), [n_of(1, P(3, 1), True), n_of(1, P(4, 2), True)],
                   id="made", admission=admission)
    assert planned_in(content) == P(1, 4)
    assert planned_in(content, admission="in") == P(3, 4)


def test_contract_added_courses_follow_suggested_order():
    content = data(courses(5), [n_of(1, P(1, 2), True),
                                n_of(1, P(1, 3, 4), True, suggested=P(1, 4))])
    plan = run(content)
    assert planned(plan) == P(1, 4)
    assert list(plan.suggested) == P(4) or list(plan.suggested) == P(1, 4)


# ---------------------------------------------------------------- AC-9

def gen_ed(*categories, **extra):
    return {"slot_credits": 5, "total_credits": 1,
            "categories": [{"code": k, "name": k, "credits": v} for k, v in categories], **extra}


def tagged(**tags):
    content = courses(5, 5)
    for cid in content:
        content[cid]["gen_ed"] = ["NSc"]
    return content


def all_slots(plan):
    return [s for q in plan.quarters for s in q.slots]


def test_ac9_labeled_courses_count_toward_gen_ed():
    content = data(tagged(), [n_of(1, P(1, 2), True), n_of(1, P(1, 3), True)],
                   gen_ed=gen_ed(("NSc", 15)))
    plan = run(content)
    assert planned(plan) == P(1, 3)
    assert all_slots(plan) == ["NSc"]
    same_courses = data(tagged(), [all_of(P(1, 3))], gen_ed=gen_ed(("NSc", 15)))
    assert plan.to_dict() == run(same_courses).to_dict()


@pytest.mark.parametrize("twice", [None, [], ["DIV"]])
@pytest.mark.parametrize("done", [[], P(1), P(2, 4)])
def test_ac9_gen_ed_is_the_same_with_and_without_the_label(twice, done):
    content = tagged()
    content["P 1"]["gen_ed"] = ["NSc", "DIV"]
    content["P 4"]["gen_ed"] = ["A&H", "DIV"]
    extra = {} if twice is None else {"can_count_twice": twice}
    ge = gen_ed(("NSc", 10), ("A&H", 10), ("DIV", 5), **extra)
    # The two lists don't overlap, so the label can't change which courses are picked.
    plain = data(content, [n_of(2, P(1, 2), None), n_of(1, P(4, 3), None)], gen_ed=ge)
    labeled = relabel(plain, 0, 1)
    assert run(labeled, done).to_dict() == run(plain, done).to_dict()


# ---------------------------------------------------------------- AC-17

def one_labeled_cases():
    base = courses(8)
    base["P 5"] = c(prereqs=[["P 6"]])
    base["P 2"]["overlaps"] = ["P 1"]
    reqs = [all_of(P(1)), n_of(2, P(1, 2, 3, 4), suggested=P(2, 4)),
            credits_of(9, P(2, 3, 5, 7, 8)), all_of(P(3))]
    return data(base, reqs)


@pytest.mark.parametrize("which", [0, 1, 2, 3])
@pytest.mark.parametrize("done", [[], P(1), P(2), P(1, 2), P(3, 4), P(2, 5, 7), span(1, 8)])
def test_ac17_one_labeled_requirement_changes_nothing(which, done):
    plain = one_labeled_cases()
    assert run(relabel(plain, which), done).to_dict() == run(plain, done).to_dict()


# ---------------------------------------------------------------- AC-18, AC-20, nothing left to add

def same_three(*extra):
    return data(courses(6), [n_of(2, P(1, 2, 3), True), n_of(2, P(1, 2, 3), True), *extra])


def test_ac18_all_three_are_planned_and_planning_ends():
    assert planned_in(same_three()) == P(1, 2, 3)


@pytest.mark.parametrize("done", [P(1), P(2, 3), P(1, 2, 3)])
def test_ac18_with_completed_courses(done):
    assert planned_in(same_three(), done) == [x for x in P(1, 2, 3) if x not in done]


def test_ac18_later_requirements_are_still_planned():
    content = same_three(n_of(1, P(4), True), n_of(1, P(1, 5), True))
    assert planned_in(content) == P(1, 2, 3, 4, 5)


def test_ac18_credits_requirements():
    content = data(courses(3), [credits_of(6, P(1, 2, 3), True), credits_of(6, P(1, 2, 3), True)])
    assert planned_in(content) == P(1, 2, 3)


@pytest.mark.parametrize("content", [pair(), physics(), same_three(), physics(reverse=True)])
def test_ac20_everything_completed_adds_nothing(content):
    assert run(content, list(content["courses"])).quarters == ()


# ---------------------------------------------------------------- AC-19, overlapping courses

def overlap(one_side="P 1", a=P(1, 4), b=P(2, 5), **b_extra):
    content = courses(6)
    other = {"P 1": "P 2", "P 2": "P 1"}[one_side]
    content[one_side]["overlaps"] = [other]
    return data(content, [n_of(1, a, True), n_of(1, b, True, **b_extra)])


@pytest.mark.parametrize("one_side", ["P 1", "P 2"])
def test_ac19_overlapping_completed_courses_count_once(one_side):
    added = planned_in(overlap(one_side), P(1, 2))
    assert added in (P(4), P(5))


def test_ac19_without_labels_nothing_is_added():
    assert planned_in(unlabeled(overlap()), P(1, 2)) == []


def test_ac19_overlapping_course_is_not_picked_for_the_other_requirement():
    assert planned_in(overlap(b=P(2, 5))) == P(1, 5)
    assert planned_in(overlap(b=P(2, 5), suggested=P(2))) == P(1, 5)


def test_ac19_completed_course_blocks_its_overlap_in_the_other_requirement():
    assert planned_in(overlap(), P(1)) == P(5)


def test_contract_overlap_picked_because_nothing_else_is_left_counts():
    content = overlap(b=P(2))
    content["degree"]["requirements"].append(n_of(1, P(6), True))
    assert planned_in(content) == P(1, 2, 6)
    assert planned_in(content, P(1)) == P(2, 6)


# ---------------------------------------------------------------- a requirement that can't be met

def test_contract_a_requirement_that_cannot_be_met_gets_close_even_if_that_adds_a_course():
    """B wants 3 of P4, P1, P3 and the labeled all_of keeps P4. Giving the completed P1 to A would
    add only P3, but B would lack 2."""
    content = data(courses(5), [all_of(P(4), True), n_of(1, P(1, 2), True),
                                n_of(3, P(4, 1, 3), True)])
    assert planned_in(content, P(1, 4)) == P(2, 3)


# ---------------------------------------------------------------- the overlap exception

def test_contract_course_planned_for_an_unlabeled_requirement_gets_no_overlap_exception():
    """P2 overlaps the completed P1 and is planned for the unlabeled requirement, so it doesn't
    count for B: B gets P3."""
    content = courses(4)
    content["P 1"]["overlaps"] = ["P 2"]
    content = data(content, [n_of(1, P(2)), n_of(1, P(1), True), n_of(1, P(2, 3), True)])
    assert planned_in(content, P(1)) == P(2, 3)


def test_contract_overlap_exception_counts_only_for_the_requirement_picked_for():
    """P2 and P3 overlap the completed P1. P2 is picked for A because nothing else is left. B lists
    only P2 and can't use A's exception, so nothing added for A would help B."""
    content = courses(4)
    content["P 1"]["overlaps"] = ["P 2", "P 3"]
    content = data(content, [n_of(1, P(1), True), n_of(1, P(2, 3), True), n_of(1, P(2), True)])
    assert planned_in(content, P(1)) == P(2)


# ---------------------------------------------------------------- AC-21

SAFETY = 60     # seconds for one partly completed major: only to show that planning ends
PARTLY = 40     # majors per level of partly completed


class TooLong(BaseException):
    pass


def mixed_major():
    content = courses(8)
    content["P 1"]["overlaps"] = ["P 2"]
    content["P 7"] = c(4, prereqs=[["P 8", "P 6"]])
    return data(content, [n_of(2, span(1, 5), True), credits_of(7, span(2, 7), True),
                          n_of(1, P(5, 6, 8), True), credits_of(12, span(1, 8))])


def test_ac21_same_input_20_times_same_plan():
    content = mixed_major()
    first = run(content, P(3)).to_dict()
    for _ in range(19):
        assert run(content, P(3)).to_dict() == first


def test_ac21_same_plan_in_processes_with_other_hash_seeds():
    content = mixed_major()
    code = ("import json,sys\n"
            "from advisor.planner import make_plan, parse_catalog\n"
            "p = make_plan(parse_catalog(json.loads(sys.argv[1])), 'AU2026', 'SP2032',\n"
            "              completed=['P 3'], max_credits=18)\n"
            "print(json.dumps(p.to_dict()))")
    out = set()
    for seed in ("0", "1", "2", "3", "4", "5"):
        env = {**os.environ, "PYTHONHASHSEED": seed, "PYTHONDONTWRITEBYTECODE": "1",
               "PYTHONPATH": str(Path(advisor.__file__).resolve().parents[1])}
        done = subprocess.run([sys.executable, "-c", code, json.dumps(content)], env=env,
                              capture_output=True, text=True, timeout=30, check=True)
        out.add(done.stdout)
    assert len(out) == 1
    assert json.loads(out.pop()) == run(content, P(3)).to_dict()


def physics_shape(seed, completed):
    """A made-up major with the shape AC-21 gives for Physics, and the completed courses. As in
    the real case, the "3 of 7", lab ("2 of 9") and capstone ("3 credits of 12") lists each share
    courses with the elective list (about 35), and so does one course of the `all_of` list."""
    rng = random.Random(seed)
    ids = iter(span(1, 200))

    def take(count):
        return [next(ids) for _ in range(count)]

    pairs = [take(2) for _ in range(6)]
    core, more, math, lab, capstone = take(10), take(7), take(11), take(9), take(12)
    shared = [rng.choice(core), *rng.sample(more, rng.randint(2, 4)),
              *rng.sample(lab, rng.randint(2, 5)), *rng.sample(capstone, rng.randint(2, 4))]
    electives = shared + take(rng.randint(33, 37) - len(shared))
    rng.shuffle(electives)

    reqs = [*(n_of(1, pair, True) for pair in pairs), all_of(core, True), n_of(3, more, True),
            n_of(2, math, True), n_of(2, lab, True), credits_of(6, electives, True),
            credits_of(3, capstone, True)]
    every = sorted({cid for req in reqs for cid in req["courses"]})
    content = data({cid: c(rng.randint(1, 5)) for cid in every}, reqs)
    count = {"none": 0, "some": rng.randint(3, len(every) // 4), "half": len(every) // 2,
             "quarter": len(every) // 4, "all": len(every)}[completed]
    return content, rng.sample(every, count)


def timed_plan(seed, completed):
    """The content, completed courses, plan and seconds. Fails if planning takes over 60 s."""
    content, done = physics_shape(seed, completed)
    catalog = parse_catalog(copy.deepcopy(content))

    def stop(*_):
        raise TooLong

    previous = signal.signal(signal.SIGALRM, stop)
    signal.alarm(SAFETY)
    try:
        began = time.perf_counter()
        plan = make_plan(catalog, "AU2026", "SP2032", completed=done, max_credits=18)
        seconds = time.perf_counter() - began
    except TooLong:
        pytest.fail(f"seed {seed}, {completed} completed: no plan after {SAFETY} s",
                    pytrace=False)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
    return content, done, plan, seconds


@pytest.mark.parametrize("seed", range(30))
@pytest.mark.parametrize("completed", ["none", "all"])
def test_ac21_physics_shaped_major_is_right_and_under_2_seconds(completed, seed):
    content, done, plan, seconds = timed_plan(seed, completed)
    assert seconds < 2, f"seed {seed}, {completed} completed: {seconds:.2f} s"
    assert problems(content, done, planned(plan)) == []
    if completed == "all":
        assert plan.quarters == ()


@pytest.mark.parametrize("completed", ["some", "quarter", "half"])
def test_ac21_partly_completed_is_right_ends_and_mostly_under_2_seconds(completed):
    """"Most" is read as at least 85% of the majors."""
    slow = []
    for seed in range(PARTLY):
        content, done, plan, seconds = timed_plan(seed, completed)
        assert problems(content, done, planned(plan)) == [], f"seed {seed}, {completed}"
        if seconds >= 2:
            slow.append((seed, round(seconds, 1)))
    assert len(slow) <= PARTLY * 15 // 100, f"{len(slow)} of {PARTLY} took 2 s or more: {slow}"


# ---------------------------------------------------------------- overlaps of one course with two

def with_overlaps(count, first_overlaps, reqs):
    content = courses(count)
    content["P 1"]["overlaps"] = first_overlaps
    return data(content, reqs)


def test_ac3_course_overlapping_two_others_is_left_out_so_both_can_count():
    content = with_overlaps(5, P(2, 3), [n_of(3, P(1, 2, 3, 4), True), n_of(1, P(3, 5), True)])
    assert planned_in(content, P(1, 2, 3)) == P(4, 5)


def test_ac3_nothing_is_added_when_the_overlapping_course_is_left_out():
    content = with_overlaps(7, P(2, 3), [n_of(3, P(1, 2, 3, 4, 5), True), n_of(1, P(6, 7), True)])
    assert planned_in(content, P(1, 2, 3, 4, 6)) == []


def test_ac8_prerequisite_that_overlaps_a_labeled_pick_does_not_count():
    """P2 is only there as P3's prerequisite and overlaps P1, so C needs P4."""
    content = courses(5)
    content["P 1"]["overlaps"] = ["P 2"]
    content["P 3"] = c(prereqs=[["P 2"]])
    content = data(content, [n_of(1, P(1, 5), True), n_of(1, P(3), True), n_of(1, P(2, 4), True)])
    assert planned_in(content) == P(1, 2, 3, 4)


# ---------------------------------------------------------------- AC-23, fewest courses

@pytest.mark.parametrize("reverse", [False, True])
def test_ac23_fewest_courses_with_different_credits(reverse):
    content_courses = courses(5)
    content_courses["P 1"] = c(5)
    reqs = [n_of(1, P(1, 2), True, name="A"), credits_of(8, P(1, 3, 4, 5), True, name="B")]
    content = data(content_courses, reqs[::-1] if reverse else reqs)
    plan = run(content, P(1))
    assert planned(plan) == P(2, 3)
    assert plan.total_credits == 6          # the planned courses; P1 is completed


# ---------------------------------------------------------------- AC-24, fewest courses, overlaps

def C(*numbers):
    return [f"C {i}" for i in numbers]


@pytest.mark.parametrize("order", ["ABC", "ACB", "BAC", "BCA", "CAB", "CBA"])
def test_ac24_fewest_courses_with_overlaps_in_every_order(order):
    content_courses = {cid: c() for cid in C(*range(100, 107))}
    content_courses["C 100"]["overlaps"] = C(102, 103, 104, 105)
    reqs = {"A": n_of(3, C(101, 103, 100, 102), True, name="A"),
            "B": n_of(1, C(105, 106), True, name="B"),
            "C": n_of(1, C(104, 103, 102), True, name="C")}
    content = data(content_courses, [reqs[k] for k in order])
    done = C(100, 104, 105)
    got = planned_in(content, done)
    assert got == C(101, 102, 103)
    assert problems(content, done, got) == []


# ---------------------------------------------------------------- AC-25, suggested courses stay

SEMINARS = ["S 1", "S 2", "S 3"]


def seminars(*others, listed=("S 1", "S 2", "S 3", "R 1"), before=()):
    content_courses = {**{s: c(1) for s in SEMINARS}, "R 1": c(3), **courses(3)}
    a = credits_of(3, list(listed), True, suggested=SEMINARS, name="A")
    return data(content_courses, [*before, a, *others])


@pytest.mark.parametrize("listed", [("S 1", "S 2", "S 3", "R 1"), ("R 1", "S 1", "S 2", "S 3")])
def test_ac25_suggested_courses_are_not_swapped_for_a_longer_one(listed):
    plan = run(seminars(listed=listed))
    assert planned(plan) == SEMINARS
    assert plan.total_credits == 3
    assert sorted(plan.suggested) == SEMINARS


@pytest.mark.parametrize("content,added", [
    (seminars(n_of(1, P(1, 2), True)), ["P 1", *SEMINARS]),
    (seminars(before=[n_of(1, P(1, 2), True)]), ["P 1", *SEMINARS]),
    (seminars(n_of(1, ["P 1", "R 1"], True)), ["P 1", *SEMINARS]),
    (seminars(n_of(1, ["S 1", "P 1"], True)), ["P 1", *SEMINARS]),
    (seminars(before=[n_of(1, ["R 1", "P 1"], True)]), ["R 1", *SEMINARS]),
    (seminars(all_of(P(2), True), n_of(2, P(1, 2, 3), True)), ["P 1", "P 2", "P 3", *SEMINARS]),
], ids=["after", "before", "shares_R", "shares_S", "R_taken_first", "with_all_of"])
def test_ac25_suggested_courses_stay_next_to_other_labeled_requirements(content, added):
    assert planned_in(content) == added


# ---------------------------------------------------------------- a course from an earlier list

@pytest.mark.parametrize("reverse", [False, True])
def test_contract_course_from_an_earlier_list_frees_one_up(reverse):
    """B can only take P1, which A has picked: P2, from A's list, is added for A."""
    reqs = [n_of(1, P(1, 2), True, name="A"), n_of(1, P(1), True, name="B")]
    content = data(courses(3), reqs[::-1] if reverse else reqs)
    plan = run(content)
    assert planned(plan) == P(1, 2)
    assert plan.total_credits == 6
