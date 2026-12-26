"""Section 1, step 6 (the second try): AC-25. And the chat tool note of section 2: AC-28.

A course offered only in summer never fits (summers are not used), so it makes its option fail."""
import copy
import re

import pytest
from fastapi.testclient import TestClient

from advisor.api import create_app
from advisor.tools import Toolbox
from sq_helpers import (adm_seq, all_of, asked, c, courses, data, missing, opt, planned, quarters,
                        run, seq, terms, tkey, write)

IDS = [f"{x} {i}" for x in "ABDEF" for i in range(1, 6)]
BODY = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18}
TOOL = dict(BODY, total_credits_earned=None)
ONE_YEAR = {"end": "SP2027"}


def cs_of(never=()):
    """Courses A 1 to F 5; those in `never` are offered only in summer."""
    out = courses(*IDS)
    for cid in never:
        out[cid] = c(offered=["SU"])
    return out


def made(reqs, never=()):
    return data(cs_of(never), list(reqs))


A = opt("a", "A 1", "A 2")
B = opt("b", "B 1", "B 2", "B 3", "B 4")
SHORT_B = opt("b", "B 1", "B 2")


# ---------------------------------------------------------------- started to default and back

def test_ac25_a_started_option_that_does_not_fit_gives_the_default():
    content = made([seq("s", A, SHORT_B)], never=["B 2"])
    assert planned(run(content, ["B 1"])) == ["A 1", "A 2"]


def test_ac25_a_default_that_does_not_fit_gives_the_started_option():
    content = made([seq("s", A, B)], never=["A 2"])
    assert planned(run(content, ["B 1"])) == ["B 2", "B 3", "B 4"]


def test_ac25_a_default_with_a_course_done_still_gives_the_started_option():
    content = made([seq("s", opt("a", "A 1", "A 2", "A 3"), B)], never=["A 3"])
    assert planned(run(content, ["A 1", "B 1"])) == ["B 2", "B 3", "B 4"]


# ---------------------------------------------------------------- only candidates are tried

@pytest.mark.parametrize("done", [[], ["A 1"]], ids=["nothing", "default_started"])
def test_ac25_an_option_the_student_has_not_started_is_never_tried(done):
    content = made([seq("s", A, SHORT_B)], never=["A 2"])
    assert missing(content, done) == ["A 2"]


def test_ac25_an_unstarted_option_is_not_tried_when_the_started_one_fails_too():
    content = made([seq("s", A, SHORT_B, opt("d", "D 1", "D 2", "D 3", "D 4"))],
                   never=["A 2", "D 2"])
    assert missing(content, ["D 1"]) == ["A 2"]  # A is the first pick (10 left, D 15)


def test_ac25_a_course_that_is_also_in_the_default_starts_no_other_option():
    content = made([seq("s", opt("a", "E 1", "A 2"), opt("b", "E 1", "B 2"))], never=["A 2"])
    assert missing(content, ["E 1"]) == ["A 2"]


def test_ac25_a_stand_in_starts_no_other_option():
    cs = cs_of(never=["A 2"])
    cs["E 1"] = c(counts_as="B 1")
    content = data(cs, [seq("s", A, SHORT_B)])
    assert missing(content, ["E 1"]) == ["A 2"]


# ---------------------------------------------------------------- the order of the candidates

def three(order, never):
    options = {"a": A, "b": B, "d": opt("d", "D 1", "D 2", "D 3", "D 4", "D 5")}
    return made([seq("s", *(options[k] for k in order))], never=never)


@pytest.mark.parametrize("order", ["abd", "adb"])
def test_ac25_candidates_are_tried_in_the_order_of_step_5(order):
    """A fails. B has 15 left, D 20: B first, wherever it stands in the data."""
    content = three(order, never=["A 2"])
    assert planned(run(content, ["B 1", "D 1"])) == ["B 2", "B 3", "B 4"]


def test_ac25_the_third_candidate_is_reached():
    content = three("abd", never=["A 2", "B 2"])
    assert planned(run(content, ["B 1", "D 1"])) == ["D 2", "D 3", "D 4", "D 5"]


@pytest.mark.parametrize("order", ["abd", "adb"])
def test_ac25_the_tie_break_of_step_5_orders_the_candidates_too(order):
    """B and D both have 15 left; D has more completed (two courses)."""
    content = three(order, never=["A 2"])
    assert planned(run(content, ["B 1", "D 1", "D 2"])) == ["D 3", "D 4", "D 5"]


def test_ac25_nothing_fits_names_what_the_first_pick_misses():
    content = three("abd", never=["A 2", "B 2", "D 2"])
    assert missing(content, ["B 1", "D 1"]) == ["A 2"]
    assert missing(content, ["B 1", "B 3", "B 4", "D 1"]) == ["B 2"]  # B is the first pick


# ---------------------------------------------------------------- a given choice is never left

def choosing(never):
    return made([asked("s", ["x", "y"],
                       opt("a", "A 1", "A 2", choice="x"),
                       opt("d", "D 1", "D 2", choice="x"),
                       opt("b", "B 1", "B 2", choice="y"))], never=never)


@pytest.mark.parametrize("done,named", [(["D 1", "B 1"], ["D 2"]), (["B 1"], ["A 2"])],
                         ids=["two_started", "other_choice_started"])
def test_ac25_a_given_choice_is_never_left(done, named):
    content = choosing(never=["A 2", "D 2"])
    assert missing(content, done, sequences={"s": "x"}) == named
    assert planned(run(content, done)) == ["B 2"]  # without the choice, B is a candidate


def test_ac25_within_a_given_choice_the_other_candidate_is_tried():
    content = choosing(never=["D 2"])
    assert planned(run(content, ["D 1", "B 1"], sequences={"s": "x"})) == ["A 1", "A 2"]


def test_ac25_the_other_choice_given():
    content = choosing(never=["B 2"])
    assert missing(content, ["B 1"], sequences={"s": "y"}) == ["B 2"]
    assert planned(run(content, ["B 1"])) == ["A 1", "A 2"]


# ---------------------------------------------------------------- two sequences

def two(never):
    return made([seq("s", A, B),
                 seq("t", opt("c", "D 1", "D 2"), opt("d", "E 1", "E 2", "E 3", "E 4"))],
                never=never)


@pytest.mark.parametrize("never,expected", [
    (["D 2"], ["A 1", "A 2", "E 2", "E 3", "E 4"]),
    (["A 2"], ["B 2", "B 3", "B 4", "D 1", "D 2"]),
    (["A 2", "D 2"], ["B 2", "B 3", "B 4", "E 2", "E 3", "E 4"]),
    ([], ["A 1", "A 2", "D 1", "D 2"]),
], ids=["only_the_second", "only_the_first", "both", "neither"])
def test_ac25_two_sequences(never, expected):
    assert planned(run(two(never), ["B 1", "E 1"])) == expected


def test_ac25_two_sequences_one_cannot_be_helped():
    content = two(["A 2", "D 2", "E 2"])
    assert missing(content, ["B 1", "E 1"]) == ["A 2", "D 2"]


# Courses of 10 credits offered in one quarter: two of the same quarter don't fit 18 credits.

def big(quarter):
    return c(10, offered=[quarter])


TIE_S = seq("s", A, opt("b", "B 1", "B 2", "B 3"))
TIE_T = seq("t", opt("c", "D 1", "D 2"), opt("d", "E 1", "E 2", "E 3"))


@pytest.mark.parametrize("reqs,expected", [
    ([TIE_S, TIE_T], ["A 1", "A 2", "E 2", "E 3"]),
    ([TIE_T, TIE_S], ["B 2", "B 3", "D 1", "D 2"]),
], ids=["s_then_t", "t_then_s"])
def test_ac25_the_same_sum_the_last_sequence_changes_first(reqs, expected):
    """a with c doesn't fit (A 2 and D 2 are both spring only); a with d and b with c both do."""
    cs = cs_of()
    cs["A 2"], cs["D 2"] = big("SP"), big("SP")
    for cid in ("B 2", "B 3", "E 2", "E 3"):
        cs[cid] = c(8)  # so that a and c, with 15 credits left, are the first picks
    assert planned(run(data(cs, reqs), ["B 1", "E 1"], **ONE_YEAR)) == expected


def three_by_three(*, f_fits):
    """s: a (15 left), b (18). t: c (25), d (26), f (32). (0,0), (1,0) and (0,1) don't fit."""
    cs = cs_of()
    cs["A 2"], cs["B 2"] = big("SP"), big("WI")
    cs["D 2"], cs["D 3"] = big("SP"), big("WI")   # c clashes with a and with b
    cs["E 2"] = big("SP")                         # d clashes with a only
    for cid in ("B 3", "E 3", "E 4", "F 2", "F 3", "F 4", "F 5"):
        cs[cid] = c(8)
    if not f_fits:
        cs["F 5"] = c(8, offered=["SU"])
    return data(cs, [TIE_S, seq("t", opt("c", "D 1", "D 2", "D 3"),
                                opt("d", "E 1", "E 2", "E 3", "E 4"),
                                opt("f", "F 1", "F 2", "F 3", "F 4", "F 5"))])


DONE = ["B 1", "E 1", "F 1"]


def test_ac25_at_the_same_sum_02_comes_before_11():
    """(0,2) and (1,1) both fit: the lower position of the first sequence wins."""
    plan = run(three_by_three(f_fits=True), DONE, **ONE_YEAR)
    assert planned(plan) == ["A 1", "A 2", "F 2", "F 3", "F 4", "F 5"]


def test_ac25_11_is_reached_when_02_does_not_fit():
    plan = run(three_by_three(f_fits=False), DONE, **ONE_YEAR)
    assert planned(plan) == ["B 2", "B 3", "E 2", "E 3", "E 4"]


def test_ac25_a_smaller_sum_comes_before_a_lower_position_of_the_first_sequence():
    """(1,0), sum 1, and (0,2), sum 2, both fit; (0,0) and (0,1) don't."""
    cs = cs_of()
    cs["A 2"] = big("SP")
    cs["D 2"] = big("SP")        # c clashes with a
    cs["E 2"] = big("SP")        # d clashes with a
    for cid in ("B 2", "B 3", "E 3", "F 2", "F 3", "F 4"):
        cs[cid] = c(8)  # left: a 15, b 16; c 15, d 18, f 24
    content = data(cs, [TIE_S, seq("t", opt("c", "D 1", "D 2"), opt("d", "E 1", "E 2", "E 3"),
                                   opt("f", "F 1", "F 2", "F 3", "F 4"))])
    plan = run(content, ["B 1", "E 1", "F 1"], **ONE_YEAR)
    assert planned(plan) == ["B 2", "B 3", "D 1", "D 2"]


# ---------------------------------------------------------------- the limit of 5 combinations

def seven(fits):
    """a (the default, first pick: 10 left) and six started options. o1 to o6 have 15 to 40 left,
    so o<k> is the k-th combination after the first picks; in the data they stand in reverse. Every
    option except o<fits> has a course that is offered only in summer."""
    cs = cs_of(never=["A 2"])
    options, done = [], []
    for k, letter in enumerate("HJKLMN", start=1):
        ids = [f"{letter} {i}" for i in range(1, k + 4)]  # one completed, k + 2 left
        for cid in ids:
            cs[cid] = c()
        if k != fits:
            cs[ids[-1]] = c(offered=["SU"])
        done.append(ids[0])
        options.append(opt(f"o{k}", *ids))
    return data(cs, [seq("s", A, *reversed(options))]), done


def test_ac25_only_the_5th_combination_after_the_first_picks_fits():
    content, done = seven(fits=5)
    assert planned(run(content, done)) == [f"M {i}" for i in range(2, 9)]


def test_ac25_only_the_6th_combination_after_the_first_picks_fits():
    content, done = seven(fits=6)
    assert missing(content, done) == ["A 2"]  # the first pick's answer, unchanged


def nine(fits):
    """Two sequences with three candidates each, in the order 0, 1, 2 (10, 15 and 20 left). The
    combinations: (0,0) (0,1) (1,0) (0,2) (1,1) (2,0) | (1,2) (2,1) (2,2). Only `fits` fits."""
    cs = cs_of()
    reqs, done = [], []
    for n, (sid, letters) in enumerate((("s", "ABD"), ("t", "HJK"))):
        options = []
        for k, letter in enumerate(letters):
            ids = [f"{letter} {i}" for i in range(1, k + 3 + (k > 0))]  # 10, 15, 20 left
            for cid in ids:
                cs[cid] = c()
            if k != fits[n]:
                cs[ids[-1]] = c(offered=["SU"])
            if k:
                done.append(ids[0])
            options.append(opt(f"{sid}{k}", *ids))
        reqs.append(seq(sid, *options))
    return data(cs, reqs), done


def test_ac25_the_limit_counts_combinations_of_two_sequences_the_5th_fits():
    content, done = nine(fits=(2, 0))
    assert planned(run(content, done)) == ["D 2", "D 3", "D 4", "D 5", "H 1", "H 2"]


def test_ac25_the_limit_counts_combinations_of_two_sequences_only_the_6th_fits():
    content, done = nine(fits=(1, 2))
    assert missing(content, done) == ["A 2", "H 2"]  # what the first picks miss


# ---------------------------------------------------------------- the first picks fit

def test_ac25_first_picks_that_fit_change_nothing():
    """The plan is the one the first pick would give written by hand."""
    content = made([seq("s", A, SHORT_B)])
    by_hand = made([all_of("B 1", "B 2")])
    assert quarters(run(content, ["B 1"])) == quarters(run(by_hand, ["B 1"]))


def test_ac25_a_first_pick_that_only_just_fits_is_kept():
    content = made([seq("s", A, B)])
    assert planned(run(content, ["B 1"], end="WI2027", max_credits=5)) == ["A 1", "A 2"]
    assert missing(content, ["B 1"], end="AU2026", max_credits=5) == ["A 2"]


# ---------------------------------------------------------------- admission

STARTS = [{"starts": "AU", "done_by": "SP"}, {"starts": "WI", "done_by": "AU"},
          {"starts": "SP", "done_by": "WI"}]


def admitted(reqs, path_reqs, never):
    cs = cs_of(never)
    cs["Z 1"] = c(majors_only=["made"])
    admission = {"question": "In?", "default": "other", "paths": [
        {"id": "in", "label": "Yes"},
        {"id": "other", "label": "Not yet", "requirements": path_reqs, "starts": STARTS}]}
    return data(cs, [*reqs, all_of("Z 1")], admission=admission)


@pytest.mark.parametrize("never,expected,opens", [
    (["A 2"], ["B 2", "B 3", "B 4", "Z 1"], "SP2027"),
    (["B 2"], ["A 1", "A 2", "Z 1"], "WI2027"),
], ids=["to_the_started", "to_the_default"])
def test_ac25_admission_follows_the_used_option(never, expected, opens):
    """B 1 done. The path of a is A 1; that of b is B 1, B 2 and B 3."""
    content = admitted([seq("s", A, B)],
                       [adm_seq("s", a=["A 1"], b=["B 1", "B 2", "B 3"])], never)
    content["courses"]["B 3"]["prereqs"] = [["B 2"]]
    plan = run(content, ["B 1"], max_credits=5)
    assert planned(plan) == expected
    assert plan.admission["opens"] == opens
    assert tkey(terms(plan)["Z 1"]) >= tkey(opens)


def test_ac25_a_sequence_only_the_admission_path_has_keeps_its_first_pick():
    """t's first pick is d (as much left as c, more completed), which fails. c would fit, but the
    degree has no sequence t."""
    content = admitted([seq("s", A, SHORT_B)],
                       [adm_seq("s", a=["A 1"], b=["B 1"]),
                        adm_seq("t", c=["D 1"], d=["E 1", "E 2"])], never=["E 1"])
    assert "E 1" in missing(content, ["E 2"])


# ---------------------------------------------------------------- sequences in the API and tool

def with_question(never):
    return made([asked("s", ["x", "y"], opt("a", "A 1", "A 2", choice="x"),
                       opt("b", "B 1", "B 2", choice="y"))], never=never)


def entry(choice, option, assumed, sid="s"):
    return {"id": sid, "choice": choice, "option": option, "label": f"Label {option}",
            "assumed": assumed}


def both(tmp_path, content, **extra):
    """(POST /plan body, make_plan tool result)"""
    path = write(tmp_path, content)
    client = TestClient(create_app(path), raise_server_exceptions=False)
    response = client.post("/plan", json=dict(BODY, **extra))
    assert response.status_code == 200, response.text
    result = Toolbox(catalog_path=path).run("make_plan", dict(TOOL, **extra))
    assert result.ok is True, result.content
    return response.json(), result.content


@pytest.mark.parametrize("never,extra,feasible,expected", [
    (["B 2"], {"completed": ["B 1"]}, True, entry("x", "a", True)),
    (["A 2"], {"completed": ["B 1"]}, True, entry("y", "b", True)),
    (["A 2", "B 2"], {"completed": ["B 1"]}, False, entry("y", "b", True)),
    (["A 2"], {}, False, entry("x", "a", True)),
    (["B 2"], {"completed": ["B 1"], "sequences": {"s": "y"}}, False, entry("y", "b", False)),
], ids=["fell_to_the_default", "fell_to_the_started", "nothing_fits", "nothing_started",
        "given_choice"])
def test_ac25_api_and_tool_name_the_used_option(tmp_path, never, extra, feasible, expected):
    for body in both(tmp_path, with_question(never), **extra):
        assert body["feasible"] is feasible, body
        assert body["sequences"] == [expected]


# ---------------------------------------------------------------- AC-28: the chat tool note

PREFIX = "Say that the plan assumes "


def the_notes(result):
    return [n for n in result["notes"] if 'the plan assumes "' in n]


def chat(tmp_path, content, **extra):
    result = Toolbox(catalog_path=write(tmp_path, content)).run("make_plan", dict(TOOL, **extra))
    assert result.ok is True, result.content
    return result.content


def note(label, sid, others):
    return (f'Say that the plan assumes "{label}" for the {sid} sequence, and that the student '
            f"can choose instead: {others}.")


@pytest.mark.parametrize("never,extra,expected", [
    ([], {}, note("Label a", "s", "Choice y")),
    ([], {"sequences": None}, note("Label a", "s", "Choice y")),
    ([], {"sequences": {}}, note("Label a", "s", "Choice y")),
    ([], {"completed": ["B 1"]}, note("Label b", "s", "Choice x")),
    (["B 2"], {"completed": ["B 1"]}, note("Label a", "s", "Choice y")),
    (["A 2"], {"completed": ["B 1"]}, note("Label b", "s", "Choice x")),
], ids=["new", "null", "empty", "continued", "second_try_default", "second_try_started"])
def test_ac28_exact_text_with_the_used_option(tmp_path, never, extra, expected):
    result = chat(tmp_path, with_question(never), **extra)
    assert result["feasible"] is True, result
    assert the_notes(result) == [expected]


def test_ac28_several_other_choices_in_order(tmp_path):
    """AMBIGUOUS: the spec doesn't say how `<labels of the other choices>` are joined. Any of the
    usual separators is accepted; the labels, their order and everything else are exact."""
    content = made([asked("s", ["x", "y", "z"], opt("a", "A 1", choice="x"),
                          opt("b", "B 1", choice="y"), opt("d", "D 1", choice="z"))])
    (found,) = the_notes(chat(tmp_path, content))
    start = note("Label a", "s", "")[:-1]
    assert found.startswith(start), found
    assert re.fullmatch(r"Choice y(, |; | or |, or )Choice z\.", found[len(start):]), found


def test_ac28_one_note_for_each_assumed_sequence(tmp_path):
    content = made([asked("math", ["m", "n"], opt("a", "A 1", choice="m"),
                          opt("b", "B 1", choice="n")),
                    asked("physics", ["p", "q"], opt("c", "D 1", choice="p"),
                          opt("d", "E 1", choice="q"))])
    assert the_notes(chat(tmp_path, content)) == [
        note("Label a", "math", "Choice n"), note("Label c", "physics", "Choice q")]
    assert the_notes(chat(tmp_path, content, sequences={"math": "n"})) == [
        note("Label c", "physics", "Choice q")]
    assert the_notes(chat(tmp_path, content, sequences={"math": "m", "physics": "q"})) == []


@pytest.mark.parametrize("choice", ["x", "y"])
def test_ac28_no_note_when_the_student_gave_a_choice(tmp_path, choice):
    result = chat(tmp_path, with_question([]), sequences={"s": choice})
    assert result["feasible"] is True
    assert not [n for n in result["notes"] if PREFIX in n or "choose instead" in n]


@pytest.mark.parametrize("extra", [{}, {"sequences": {"s": "x"}}], ids=["assumed", "given"])
def test_ac28_no_note_when_nothing_fits_at_all(tmp_path, extra):
    """A 2 ends a chain of 40 prerequisites: longer than the longest window allowed."""
    content = with_question([])
    chain = [f"G {i}" for i in range(1, 41)]
    for before, cid in zip([None, *chain], chain):
        content["courses"][cid] = c(prereqs=[[before]] if before else [])
    content["courses"]["A 2"] = c(prereqs=[["G 40"]])
    result = chat(tmp_path, content, **extra)
    assert result["feasible"] is False
    assert not [o for o in result.get("options", []) if o.get("plan")], result["options"]
    assert PREFIX not in str(result) and "choose instead" not in str(result)


def test_ac28_the_note_is_there_when_only_the_options_hold_plans(tmp_path):
    """Section 2: "A plan counts as shown also when it is only among the tool's options for a
    higher limit or a later graduation." Here the options use summers."""
    result = chat(tmp_path, with_question(["A 2"]))
    assert result["feasible"] is False
    assert [o for o in result["options"] if o.get("plan")], result["options"]
    assert the_notes(result) == [note("Label a", "s", "Choice y")]


@pytest.mark.parametrize("content", [made([seq("s", A, SHORT_B)]), made([all_of("A 1")])],
                         ids=["no_question", "no_sequence"])
def test_ac28_no_note_for_a_major_without_a_question(tmp_path, content):
    result = chat(tmp_path, copy.deepcopy(content))
    assert result["feasible"] is True
    assert PREFIX not in str(result) and "choose instead" not in str(result)


def test_ac28_no_note_for_the_sequence_without_a_question_next_to_one_with(tmp_path):
    content = with_question([])
    content["degree"]["requirements"].append(seq("t", opt("g", "D 1"), opt("h", "E 1")))
    assert the_notes(chat(tmp_path, content)) == [note("Label a", "s", "Choice y")]
