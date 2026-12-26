"""AC-12: the planner against the independent rule and checker of sq_brute, on 2,000 random small
catalogs with fixed seeds, after proving that the checker catches broken plans."""
import copy
import random
from collections import Counter

import pytest
from fastapi.testclient import TestClient

from advisor.api import create_app
from advisor.planner import CatalogError, InfeasiblePlanError, make_plan, parse_catalog
from sq_brute import (allowed_options, combinations, expand, flat, make_catalog, only, pick,
                      problems, stand_ins,
                      tkey)
from sq_helpers import adm_seq, all_of, c, courses, data, n_of, opt, quarters, seq, write

COUNT = 2000
START, END = "AU2026", "SP2032"  # the longest window allowed
TIGHT_COUNT = 6000  # step 6 is reached in a few cases in a hundred


# ---------------------------------------------------------------- the checker itself

def sample():
    cs = courses("A 1", "A 2", "A 3", "B 1", "B 2", "D 1", "D 2", "E 1")
    cs["A 2"]["prereqs"] = [["A 1"]]
    cs["D 1"] = c(offered=["AU"])
    cs["M 1"] = c()
    cs["H 1"] = c(counts_as="M 1")
    cs["Z 1"] = c(majors_only=["made"])
    admission = {"question": "In?", "default": "other", "paths": [
        {"id": "in", "label": "Yes"},
        {"id": "other", "label": "Not yet", "requirements": [adm_seq("s", a=["A 1"], b=["B 1"])],
         "starts": [{"starts": "WI", "done_by": "AU"}]}]}
    two = seq("s", opt("a", "A 1", ["A 2", "A 3"], "D 1"), opt("b", "B 1", "B 2"), own=True)
    return data(cs, [two, n_of(1, "D 1", "D 2", own_courses=True), all_of("M 1"), all_of("Z 1")],
                admission=admission)


GOOD = [("AU2026", ["A 1", "D 1", "M 1"]), ("WI2027", ["A 2", "D 2", "Z 1"])]
LIMITS = dict(max_credits=15, start="AU2026", end="SP2027", opens="WI2027")


def check(rows, completed=(), content=None, **kw):
    return problems(content or sample(), list(completed), rows, **{**LIMITS, **kw})


def test_ac12_checker_accepts_a_good_plan():
    assert check(GOOD) == []


def changed(**rows):
    out = {term: list(row) for term, row in GOOD}
    out.update(rows)
    return [(t, out[t]) for t in sorted(out, key=tkey)]


BROKEN = {
    "missing_course": (changed(WI2027=["D 2", "Z 1"]), "lacks"),
    "two_options_mixed": (changed(WI2027=["B 2", "D 2", "Z 1"]), "lacks"),
    "a_course_of_the_other_option_added": (changed(SP2027=["B 2"]), "without a reason"),
    "unrelated_course": (changed(SP2027=["E 1"]), "without a reason"),
    "two_courses_for_one_slot": (changed(SP2027=["A 3"]), "planned for the slot"),
    "prerequisite_in_the_same_quarter": (
        [("AU2026", ["A 1", "A 2", "D 1"]), ("WI2027", ["M 1", "D 2", "Z 1"])], "prerequisite"),
    "not_offered": (changed(AU2026=["A 1", "M 1"], WI2027=["A 2", "D 2", "Z 1"],
                            SP2027=["D 1"]), "not offered"),
    "too_many_credits": (changed(AU2026=["A 1", "D 1", "M 1", "D 2"], WI2027=["A 2", "Z 1"]),
                         "too many credits"),
    "summer": (changed(SU2027=["E 1"]), "summer"),
    "after_the_end": (changed(AU2027=["E 1"]), "outside the window"),
    "twice": (changed(SP2027=["A 1"]), "twice"),
    "double_use": (changed(WI2027=["A 2", "Z 1"]), "two labeled requirements"),
    "before_the_major_opens": (
        [("AU2026", ["A 1", "D 1", "Z 1"]), ("WI2027", ["A 2", "D 2", "M 1"])], "major opens"),
    "admission_course_too_late": (
        [("AU2026", ["M 1", "D 1"]), ("WI2027", ["A 1", "D 2", "Z 1"]), ("SP2027", ["A 2"])],
        "opens before"),
}


@pytest.mark.parametrize("name", BROKEN)
def test_ac12_checker_catches_a_broken_plan(name):
    rows, word = BROKEN[name]
    found = check(rows)
    assert any(word in p for p in found), found


def test_ac12_checker_catches_a_completed_course_planned_again():
    assert any("again" in p for p in check(GOOD, ["A 1"]))


def test_ac12_checker_uses_the_picked_option_not_any_option():
    """With B 1 completed, B is picked; the plan of option A is then wrong."""
    assert any("picked option b" in p for p in check(GOOD, ["B 1"]))


def test_ac12_checker_stand_ins():
    rows = [("AU2026", ["A 1", "D 1"]), ("WI2027", ["A 2", "D 2", "Z 1"])]
    assert check(rows, ["H 1"]) == []
    assert any("lacks" in p for p in check(rows))


def test_ac12_checker_catches_overlapping_courses():
    content = sample()
    content["courses"]["A 1"]["overlaps"] = ["D 1"]
    content["courses"]["D 1"]["overlaps"] = ["A 1"]
    assert any("overlaps" in p for p in check(GOOD, content=content))


@pytest.mark.parametrize("completed,sequences,expected", [
    ([], None, "a"), (["B 1"], None, "b"), (["B 1"], {"s": "x"}, "a"), ([], {"s": "y"}, "b"),
    (["B 1", "D 1"], None, "a"), (["H 1"], None, "a"),
])
def test_ac12_the_oracle_on_known_cases(completed, sequences, expected):
    cs = {**courses("A 1", "A 2", "B 1", "B 2", "D 1", "M 1"), "H 1": c(counts_as="M 1")}
    content = data(cs, [seq("s", opt("a", "M 1", "D 1", choice="x"),
                            opt("b", "B 1", "B 2", choice="y"))])
    if completed == ["B 1", "D 1"]:
        content["courses"]["D 1"]["credits"] = 8  # a tie of 5 left; more completed in a
    assert expand(content, completed, sequences)[1]["s"]["id"] == expected


# ---------------------------------------------------------------- the random catalogs

def attempt(content, completed, sequences=None, **kw):
    """(plan, None) or (None, what doesn't fit)."""
    try:
        return make_plan(parse_catalog(copy.deepcopy(content)), completed=completed,
                         sequences=sequences, **kw), None
    except InfeasiblePlanError as e:
        return None, (sorted(e.unscheduled), sorted(e.unscheduled_slots))


def by_step_6(content, completed, sequences, **kw):
    """(the options the plan must use, their position in the order of step 6, what a plan with
    only those options gives). "Fits" is asked of the planner on the catalog that has only the
    options of one combination; which combinations, and in what order, is sq_brute's."""
    first = None
    every = combinations(content, completed, sequences)
    for position, picked in enumerate(every):
        got = attempt(only(content, picked), completed, **kw)
        if got[0] is not None:
            return picked, position, got
        first = first or got
    return every[0], None, first


def used_options(content, completed, sequences, limit):
    return by_step_6(content, completed, sequences, start=START, graduate_by=END,
                     max_credits=limit)[0]


def solve(seed):
    content, completed, sequences, limit = make_catalog(seed)
    original = copy.deepcopy(content)
    got = make_plan(parse_catalog(content), START, END, completed=completed,
                    max_credits=limit, sequences=sequences)
    assert content == original
    return content, completed, sequences, limit, got


def one(seed, seen):
    content, completed, sequences, limit, got = solve(seed)
    picked = used_options(content, completed, sequences, limit)
    opens = got.admission["opens"] if got.admission else None
    rows = [(q.term, list(q.courses)) for q in got.quarters]
    found = problems(content, completed, rows, max_credits=limit, start=START, end=END,
                     sequences=sequences, opens=opens, used=picked)
    if found:
        return f"invalid: {found}"

    # how much of the rule this catalog exercised
    seqs = [r for r in content["degree"]["requirements"] if r["type"] == "sequence"]
    cs = content["courses"]
    seen["two_sequences"] += len(seqs) == 2
    seen["admission"] += opens is not None
    seen["labeled"] += any(r.get("own_courses") for r in content["degree"]["requirements"])
    seen["choice_given"] += bool(sequences)
    for req in seqs:
        choice = (sequences or {}).get(req["id"])
        allowed = allowed_options(req, completed, choice)
        chosen = picked[req["id"]]
        if "question" in req:
            if choice is None:
                every = {x for o in req["options"] for x in flat(o)}
                seen["kept_to_first_choice"] += (len(allowed) < len(req["options"])
                                                 and bool(every & set(completed)))
                seen["opened_to_all"] += len(allowed) == len(req["options"])
            seen["second_choice_listed_first"] += (req["options"][0]["choice"]
                                                   != req["choices"][0]["id"])
        seen["not_the_default"] += chosen["id"] != allowed[0]["id"]
        seen["stand_in_fills"] += any(x in stand_ins(cs, completed) for x in flat(chosen))
        seen["several_slot"] += any(len(s) > 1 for s in chosen["slots"])
        lefts = [sum(cs[s[0]]["credits"] for s in o["slots"]
                     if not set(s) & (set(completed) | stand_ins(cs, completed)))
                 for o in allowed if set(flat(o)) & set(completed)]
        seen["ties"] += len(lefts) != len(set(lefts))
        seen["done"] += all(set(s) & set(completed) for s in chosen["slots"])
    return None


def over_all_seeds(check_seed, count=COUNT):
    failures = {}
    for seed in range(count):
        try:
            failure = check_seed(seed)
        except Exception as e:  # report the seed, and go on
            failure = f"{type(e).__name__}: {e}"
        if failure:
            failures[seed] = failure
    assert not failures, (f"{len(failures)} of {count} catalogs fail, seeds "
                          f"{sorted(failures)[:20]}; first: {list(failures.items())[:2]}")


def test_ac12_every_plan_is_valid():
    seen = Counter()
    over_all_seeds(lambda seed: one(seed, seen))
    for key, least in [("two_sequences", 700), ("admission", 300), ("labeled", 300),
                       ("choice_given", 300), ("not_the_default", 300), ("stand_in_fills", 50),
                       ("several_slot", 500), ("ties", 50), ("done", 100),
                       ("kept_to_first_choice", 100), ("opened_to_all", 100),
                       ("second_choice_listed_first", 200)]:
        assert seen[key] >= least, (key, dict(seen))


def test_ac12_the_reported_option_equals_the_rule(tmp_path):
    """The option that POST /plan names, for every catalog. A sequence without a question is given
    one for this, so step 2 then applies to it too."""
    path = tmp_path / "cat.json"

    def check_seed(seed):
        content, completed, sequences, limit = make_catalog(seed)
        asked = [r for r in content["degree"]["requirements"] if r["type"] == "sequence"]
        for req in asked:
            if "question" not in req:
                req["question"] = f"Which {req['id']}?"
                req["choices"] = [{"id": "c0", "label": "C0"}, {"id": "c1", "label": "C1"}]
                for i, option in enumerate(req["options"]):
                    option["choice"] = f"c{i % 2}"
        picked = used_options(content, completed, sequences, limit)
        want = [{"id": r["id"], "choice": picked[r["id"]]["choice"],
                 "option": picked[r["id"]]["id"], "label": picked[r["id"]]["label"],
                 "assumed": r["id"] not in (sequences or {})} for r in asked]
        write(tmp_path, content)
        client = TestClient(create_app(path), raise_server_exceptions=False)
        response = client.post("/plan", json={"start": START, "graduate_by": END,
                                              "max_credits": limit, "completed": completed,
                                              "sequences": sequences})
        got = response.json().get("sequences") if response.status_code == 200 else response.text
        return None if got == want else f"got {got}, the rule gives {want}"

    over_all_seeds(check_seed)


def as_good_as_by_hand(mine, theirs, of_picked):
    """"A sequence may plan fewer courses than the same requirements written by hand, never more":
    no more courses than by hand, and each course not in the hand-written plan belongs to a picked
    option."""
    return len(mine) <= len(theirs) and set(mine) - set(theirs) <= set(of_picked)


@pytest.mark.parametrize("mine,theirs,expected", [
    (["A"], ["A", "B"], True), (["A", "S"], ["A", "B"], True), (["S"], ["A", "B"], True),
    (["A", "X"], ["A", "B"], False), (["A", "B", "S"], ["A", "B"], False),
])
def test_ac12_the_comparison_with_the_hand_written_plan(mine, theirs, expected):
    assert as_good_as_by_hand(mine, theirs, ["S"]) is expected


def test_ac12_same_plan_as_todays_requirements_where_the_sequence_stands():
    """The same plan as the catalog with the all_of and n_of written by hand, in the sequence's
    place; or never more courses than by hand, every course that isn't in the hand-written plan
    belonging to a picked option. (Validity: test_ac12_every_plan_is_valid.)"""
    compared = Counter()

    def check_seed(seed):
        content, completed, sequences, limit, got = solve(seed)
        plain, picked = expand(content, completed, sequences,
                               used_options(content, completed, sequences, limit))
        want = make_plan(parse_catalog(plain), START, END, completed=completed, max_credits=limit)
        if quarters(got) == quarters(want) and got.admission == want.admission:
            compared["identical"] += 1
            return None
        mine = [x for q in got.quarters for x in q.courses]
        theirs = [x for q in want.quarters for x in q.courses]
        of_picked = {x for option in picked.values() for x in flat(option)}
        if as_good_as_by_hand(mine, theirs, of_picked):
            compared["different"] += 1
            return None
        compared["wrong"] += 1
        return f"planned {sorted(mine)}, by hand {sorted(theirs)}, picked {sorted(of_picked)}"

    over_all_seeds(check_seed)
    assert compared["identical"] >= COUNT // 2, dict(compared)


def test_ac12_the_oracle_of_step_6_stops_after_5_more_combinations():
    cs = courses(*[f"{x} {i}" for x in "AB" for i in (1, 2, 3)])
    content = data(cs, [seq(sid, *(opt(f"{sid}{i}", f"{x} {i}") for i in (1, 2, 3)))
                        for sid, x in (("s", "A"), ("t", "B"))])
    got = [(x["s"]["id"], x["t"]["id"])
           for x in combinations(content, ["A 2", "A 3", "B 2", "B 3"])]
    # s2 and s3 have nothing left, s1 has 5 left, so the order is s2, s3, s1 (t the same).
    # Positions (0,0) (0,1) (1,0) (0,2) (1,1) (2,0); (1,2), (2,1) and (2,2) are never tried.
    assert got == [("s2", "t2"), ("s2", "t3"), ("s3", "t2"), ("s2", "t1"), ("s3", "t3"),
                   ("s1", "t2")]


def test_ac12_the_generator_is_fixed_and_the_oracle_matters():
    """The same seed gives the same case; and often the rule picks another option than the first."""
    assert make_catalog(7) == make_catalog(7)
    moved = 0
    for seed in range(300):
        content, completed, _, _ = make_catalog(seed)
        for req in content["degree"]["requirements"]:
            if req["type"] == "sequence":
                moved += pick(content["courses"], req, completed)["id"] != req["options"][0]["id"]
    assert moved >= 40, moved


# ---------------------------------------------------------------- step 6 on tight windows (AC-25)

def test_ac12_the_oracle_of_step_6_on_known_cases():
    cs = courses("A 1", "A 2", "B 1", "B 2", "D 1", "D 2", "E 1", "E 2")
    first = seq("s", opt("a", "A 1", "A 2"), opt("b", "B 1", "B 2"))
    second = seq("t", opt("c", "D 1", "D 2"), opt("d", "E 1", "E 2"))
    content = data(cs, [first, second])
    got = [(x["s"]["id"], x["t"]["id"]) for x in combinations(content, ["B 1", "E 1"])]
    assert got == [("b", "d"), ("b", "c"), ("a", "d"), ("a", "c")]
    assert [(x["s"]["id"], x["t"]["id"]) for x in combinations(content, [])] == [("a", "c")]
    forced = only(content, {"s": first["options"][0], "t": second["options"][1]})
    plan = make_plan(parse_catalog(forced), START, END, completed=["B 1", "D 1"])
    assert sorted(x for q in plan.quarters for x in q.courses) == ["A 1", "A 2", "E 1", "E 2"]


def make_tight(seed):
    """A random catalog of make_catalog in which, for each sequence, a course of one option is
    never offered (summer only), courses of most options are completed, and the window is often
    short."""
    content, completed, sequences, limit = make_catalog(seed)
    rng = random.Random(f"tight-{seed}")
    cs = content["courses"]
    done = set(completed)
    for req in content["degree"]["requirements"]:
        if req["type"] != "sequence":
            continue
        for option in req["options"]:
            if rng.random() < 0.7:
                done.add(rng.choice(rng.choice(option["slots"])))
        option = rng.choice(req["options"])
        left = [slot for slot in option["slots"] if not set(slot) & done]
        if left and rng.random() < 0.8:
            cs[rng.choice(left)[0]]["offered"] = ["SU"]
    end = rng.choice(["SP2027", "AU2027", END, END])
    return content, sorted(done), sequences, limit, end


def test_ac12_step_6_on_random_catalogs_with_tight_windows():
    seen = Counter()

    def check_seed(seed):
        content, completed, sequences, limit, end = make_tight(seed)
        kw = dict(start=START, graduate_by=end, max_credits=limit)
        try:
            parse_catalog(copy.deepcopy(content))
        except CatalogError:
            seen["invalid_catalog"] += 1
            return None
        picked, position, (want, missed) = by_step_6(content, completed, sequences, **kw)
        got, got_missed = attempt(content, completed, sequences, **kw)
        firsts = combinations(content, completed, sequences)[0]
        if want is None:
            seen["infeasible"] += 1
            if got is not None:
                return f"a plan {quarters(got)}, but no combination of candidates fits"
            return None if got_missed == missed else (
                f"named {got_missed}, the first picks miss {missed}")
        if got is None:
            return f"infeasible {got_missed}, but {[o['id'] for o in picked.values()]} fits"
        changed = [sid for sid in picked if picked[sid]["id"] != firsts[sid]["id"]]
        seen["second_try"] += position > 0
        seen["later_than_the_second"] += position > 1
        seen["two_changed"] += len(changed) == 2
        seen["one_of_two_changed"] += len(changed) == 1 and len(picked) == 2
        seen["second_try_with_choice"] += position > 0 and bool(sequences)
        seen["second_try_with_admission"] += position > 0 and got.admission is not None
        if (quarters(got), got.admission) != (quarters(want), want.admission):
            return (f"used {[o['id'] for o in picked.values()]}: planned {quarters(got)}, "
                    f"expected {quarters(want)}")
        return None

    over_all_seeds(check_seed, TIGHT_COUNT)
    print(f"\nstep 6: {dict(seen)}")
    assert seen["invalid_catalog"] <= TIGHT_COUNT // 10, dict(seen)
    for key, least in [("second_try", 100), ("infeasible", 200), ("later_than_the_second", 5),
                       ("two_changed", 3), ("one_of_two_changed", 20),
                       ("second_try_with_choice", 10), ("second_try_with_admission", 5)]:
        assert seen[key] >= least, (key, dict(seen))
