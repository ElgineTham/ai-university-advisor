"""Section 5 of specs/econ-physics.md on small made-up degree files: AC-26, AC-27, AC-28, the
`placement` field, the labeled search card, and AC-23's note and /majors field."""
import copy
import hashlib
import json

import pytest

from advisor.planner import CatalogError, InfeasiblePlanError, make_plan, parse_catalog

from ep_helpers import CARD_SENTENCE, LANGUAGE_NOTE, tkey

QUARTERS = ["AU", "WI", "SP", "SU"]


def course(credits=5, prereqs=(), labels=(), **extra):
    return {"title": "T", "credits": credits, "prereqs": [list(g) for g in prereqs],
            "offered": list(QUARTERS), "offered_verified": True, "gen_ed": list(labels),
            "source": "https://www.washington.edu/x", **extra}


def made_up(courses, requirements=None, gen_ed=None, **degree):
    data = {"courses": copy.deepcopy(courses),
            "degree": {"name": "Made Up", "id": "made", "requirements": requirements or [
                {"type": "all_of", "name": "Core", "courses": list(courses)}], **degree}}
    if gen_ed is not None:
        data["gen_ed"] = copy.deepcopy(gen_ed)
    return data


def gen_ed(categories, **extra):
    """The categories the department limit may name exist in every file, with 0 credits unless
    given: a code that the file doesn't define is an unknown gen-ed code."""
    given = dict(categories)
    codes = [*given, *(c for c in ("A&H", "SSc", "NSc", "AoI") if c not in given)]
    return {"slot_credits": 1, "total_credits": 1, "categories": [
        {"code": c, "name": f"Name {c}", "credits": given.get(c, 0)} for c in codes], **extra}


def plan(data, **kw):
    kw.setdefault("max_credits", 20)
    before = copy.deepcopy(data)
    out = make_plan(parse_catalog(data), "AU2026", "SP2032", **kw)
    assert data == before, "the input was changed"
    return out


def slots(result, code):
    return sum(q.slots.count(code) for q in result.quarters)


# ---------------------------------------------------------------- AC-27 department_limit

LIMIT = {"department": "ECON", "credits": 15, "categories": ["A&H", "SSc", "NSc", "AoI"]}


def econ(sizes, dept="ECON", limit=LIMIT, label="SSc"):
    courses = {f"{dept} {101 + i}": course(n, labels=[label]) for i, n in enumerate(sizes)}
    extra = {"department_limit": limit} if limit else {}
    return made_up(courses, gen_ed=gen_ed([(label, 30)], **extra))


@pytest.mark.parametrize("sizes,counted", [
    ([5, 5, 4], 14), ([5, 5, 5], 15), ([5, 5, 6], 15), ([10, 10], 15), ([5, 5, 5, 5], 15),
], ids=["14", "exactly_15", "16", "a_course_over_counts_with_what_is_left", "20"])
def test_ac27_department_limit_counts_at_most_15(sizes, counted):
    assert slots(plan(econ(sizes)), "SSc") == 30 - counted


def test_ac27_without_the_field_nothing_changes():
    assert slots(plan(econ([5, 5, 5, 5], limit=None)), "SSc") == 10


def test_ac27_completed_courses_count_against_the_limit_too():
    result = plan(econ([10, 10]), completed=["ECON 101", "ECON 102"])
    assert slots(result, "SSc") == 15


@pytest.mark.parametrize("dept,limited_to,counted", [
    ("ECONX", "ECON", 20), ("ECON", "ECONX", 20), ("ECON", "ECO", 20),
    ("Q SCI", "SCI", 20), ("Q SCI", "Q SCI", 15),
])
def test_ac27_the_department_is_matched_exactly(dept, limited_to, counted):
    data = econ([10, 10], dept=dept, limit=dict(LIMIT, department=limited_to))
    assert slots(plan(data), "SSc") == 30 - counted


def test_ac27_the_limit_is_for_the_listed_categories_together():
    courses = {"ECON 101": course(10, labels=["A&H"]), "ECON 102": course(10, labels=["SSc"]),
               "ECON 103": course(10, labels=["W"])}
    data = made_up(courses, gen_ed=gen_ed([("A&H", 20), ("SSc", 20), ("W", 20)],
                                          department_limit=LIMIT))
    result = plan(data)
    assert slots(result, "A&H") + slots(result, "SSc") == 40 - 15
    assert slots(result, "W") == 10, "W is not in the limit's categories"


# ---------------------------------------------------------------- AC-28 min_credits

def waiting(min_credits=None, starts=None, majors_only=True):
    """PRE 101 -> 102 -> 103 are the admission courses (finished in SP2027 at the earliest),
    AAA 101 is the course that waits, and twelve FIL courses give the credits. 15 a quarter:
    15, 30, 45 credits by the end of AU2026, WI2027, SP2027; 60 by AU2027."""
    courses = {"PRE 101": course(), "PRE 102": course(prereqs=[["PRE 101"]]),
               "PRE 103": course(prereqs=[["PRE 102"]]),
               "AAA 101": course(**({"majors_only": ["made"]} if majors_only else {})),
               **{f"FIL {101 + i}": course() for i in range(12)}}
    path = {"id": "no", "label": "No",
            "requirements": [{"type": "all_of", "courses": ["PRE 103"]}],
            "starts": starts or [{"starts": "WI", "done_by": "AU"},
                                 {"starts": "SP", "done_by": "WI"},
                                 {"starts": "AU", "done_by": "SP"}]}
    if min_credits is not None:
        path["min_credits"] = min_credits
    return made_up(courses, admission={"question": "In?", "default": "no", "paths": [
        {"id": "yes", "label": "Yes"}, path]})


def opened(data, **kw):
    result = plan(data, max_credits=15, **kw)
    opens = result.admission["opens"]
    when = [q.term for q in result.quarters if "AAA 101" in q.courses]
    assert len(when) == 1 and tkey(when[0]) >= tkey(opens), (when, opens)
    return opens, when[0]


@pytest.mark.parametrize("minimum,opens", [
    (None, "AU2027"), (0, "AU2027"), (30, "AU2027"),
    (45, "AU2027"),   # reached exactly in the quarter the courses finish
    (46, "WI2028"),   # one quarter later
    (60, "WI2028"), (61, "SP2028"),
])
def test_ac28_min_credits_delays_the_opening(minimum, opens):
    assert opened(waiting(minimum)) == (opens, opens)


ONLY_WINTER = [{"starts": "WI", "done_by": "SU"}]
NINE = ["PRE 101", "PRE 102", "PRE 103", *[f"FIL {101 + i}" for i in range(6)]]


def test_ac28_reached_already_before_the_start():
    assert opened(waiting(45, ONLY_WINTER), completed=NINE)[0] == "WI2027"


def test_ac28_one_course_short_before_the_start():
    """40 credits completed: 45 is reached in AU2026, after the summer that counts for WI2027."""
    assert opened(waiting(45, ONLY_WINTER), completed=NINE[:-1])[0] == "WI2028"


def test_ac28_never_reached_within_the_plan():
    with pytest.raises(InfeasiblePlanError) as e:
        plan(waiting(400), max_credits=15)
    assert "AAA 101" in e.value.unscheduled


def test_ac28_never_reached_without_a_course_that_waits():
    result = plan(waiting(400, majors_only=False), max_credits=15)
    assert result.admission["opens"] is None
    assert "AAA 101" in [c for q in result.quarters for c in q.courses]


# ---------------------------------------------------------------- placement (section 5)

def placed(placement):
    point = {"id": "math", "question": "Where?", "default": "M 124", "options": [
        {"course": "M 120", "label": "Pre", "done_by": []},
        {"course": "M 124", "label": "Calc", "done_by": []}]}
    if placement is not None:
        point["placement"] = placement
    return made_up({"M 120": course(), "M 124": course()},
                   requirements=[{"type": "all_of", "courses": ["M 124"]}],
                   starting_points=[point])


@pytest.mark.parametrize("placement", [None, False])
def test_contract_without_placement_an_option_must_lead_to_the_next(placement):
    with pytest.raises(CatalogError):
        parse_catalog(placed(placement))


def test_ac10_placement_options_are_still_taken_in_order():
    result = plan(placed(True), starting_points={"math": "M 120"})
    terms = {c: q.term for q in result.quarters for c in q.courses}
    assert tkey(terms["M 120"]) < tkey(terms["M 124"])
    default = plan(placed(True))
    assert [c for q in default.quarters for c in q.courses] == ["M 124"]


# ---------------------------------------------------------------- AC-26 invalid values

def good_limit_data(**changes):
    data = econ([5])
    data["gen_ed"].update(changes)
    return data


def test_ac26_the_base_files_are_valid():
    parse_catalog(good_limit_data())
    parse_catalog(good_limit_data(foreign_language=15))
    parse_catalog(waiting(45))
    parse_catalog(placed(True))


@pytest.mark.parametrize("bad", [
    5, "ECON", ["ECON"], True,
    dict(LIMIT, department=5), dict(LIMIT, department=None), dict(LIMIT, department=["ECON"]),
    dict(LIMIT, credits="15"), dict(LIMIT, credits=15.5), dict(LIMIT, credits=True),
    dict(LIMIT, credits=None), dict(LIMIT, credits=-1),
    dict(LIMIT, categories="SSc"), dict(LIMIT, categories=[5]), dict(LIMIT, categories=None),
    dict(LIMIT, categories=["XYZ"]), dict(LIMIT, categories=["SSc", "XYZ"]),
    dict(LIMIT, extra=1), dict(LIMIT, Department="ECON"),
], ids=repr)
def test_ac26_bad_department_limit(bad):
    data = econ([5])
    data["gen_ed"] = gen_ed([("A&H", 1), ("SSc", 1), ("NSc", 1), ("AoI", 1)])
    data["gen_ed"]["department_limit"] = bad
    data["courses"]["ECON 101"]["gen_ed"] = ["SSc"]
    with pytest.raises(CatalogError):
        parse_catalog(data)


@pytest.mark.parametrize("bad", ["15", 15.5, True, [15], {"credits": 15}, -1], ids=repr)
def test_ac26_bad_foreign_language(bad):
    with pytest.raises(CatalogError):
        parse_catalog(good_limit_data(foreign_language=bad))


@pytest.mark.parametrize("bad", ["45", 45.5, True, [45], -1], ids=repr)
def test_ac26_bad_min_credits(bad):
    with pytest.raises(CatalogError):
        parse_catalog(waiting(bad))


@pytest.mark.parametrize("bad", ["yes", "true", 1, 0, [True], {}], ids=repr)
def test_ac26_bad_placement(bad):
    with pytest.raises(CatalogError):
        parse_catalog(placed(bad))


# ---------------------------------------------------------------- search cards

def requirement_cards(tmp_path, data):
    from advisor.knowledge.ingest import build_index

    data = dict(data, gen_ed=gen_ed([("SSc", 1)]), source={"urls": ["https://www.washington.edu/x"], "fetched": "2026-01-01"})
    path = tmp_path / "cat.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    (tmp_path / "desc.json").write_text("{}", encoding="utf-8")
    (tmp_path / "sources").mkdir()

    def embed(texts):
        return [[1.0, int(hashlib.sha256(t.encode()).hexdigest()[:4], 16) / 65536, 0.0]
                for t in texts]

    build_index(path, tmp_path / "desc.json", tmp_path / "sources", tmp_path / "db",
                tmp_path / "m.jsonl", embed=embed, embedder_name="fake-ep")
    rows = [json.loads(x) for x in (tmp_path / "m.jsonl").read_text("utf-8").splitlines()]
    return [r for r in rows if r["type"] == "requirement"]


def test_contract_labeled_requirement_card_ends_with_the_sentence(tmp_path):
    courses = {f"P {100 + i}": course() for i in range(4)}
    data = made_up(courses, requirements=[
        {"type": "n_of", "n": 1, "name": "Alpha rule", "courses": ["P 100", "P 101"],
         "own_courses": True},
        {"type": "n_of", "n": 1, "name": "Beta rule", "courses": ["P 101", "P 102"],
         "own_courses": False},
        {"type": "all_of", "name": "Gamma rule", "courses": ["P 103"]}])
    cards = requirement_cards(tmp_path, data)
    assert len(cards) == 3
    for card in cards:
        labeled = "Alpha rule" in card["title"] + card["text"]
        assert card["text"].rstrip().endswith(CARD_SENTENCE) is labeled, card["text"]
        assert card["text"].count(CARD_SENTENCE) == int(labeled), card["text"]


# ---------------------------------------------------------------- AC-23: the note and /majors

PLAN_INPUT = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18,
              "total_credits_earned": None}


def written(tmp_path, data, name="cat.json"):
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def small(foreign=None, courses=1):
    extra = {"foreign_language": foreign} if foreign is not None else {}
    return made_up({f"A {101 + i}": course() for i in range(courses)},
                   gen_ed=gen_ed([("SSc", 1)], **extra))


def tool(tmp_path, data, **inp):
    from advisor.tools import Toolbox

    res = Toolbox(catalog_path=written(tmp_path, data)).run("make_plan", dict(PLAN_INPUT, **inp))
    assert res.ok is True, res.content
    return res.content


@pytest.mark.parametrize("foreign,count", [(15, 1), (None, 0)])
def test_ac23_language_note_follows_the_field(tmp_path, foreign, count):
    got = tool(tmp_path, small(foreign))
    assert got["feasible"] is True
    assert got["notes"].count(LANGUAGE_NOTE) == count, got["notes"]
    assert len([n for n in got["notes"] if "foreign language" in n]) == count, got["notes"]


def test_ac23_another_number_of_credits_still_gives_one_note(tmp_path):
    """AMBIGUITY: the spec's text says 15 and doesn't say what it says for another number."""
    got = tool(tmp_path, small(10))
    assert len([n for n in got["notes"] if "foreign language" in n]) == 1, got["notes"]


def test_ac23_language_note_also_when_only_an_option_has_a_plan(tmp_path):
    got = tool(tmp_path, small(15, courses=3), graduate_by="AU2026", max_credits=5)
    assert got["feasible"] is False and any(o["plan"] for o in got["options"]), got
    assert got["notes"].count(LANGUAGE_NOTE) == 1, got["notes"]


def test_ac23_the_note_does_not_change_the_plan(tmp_path):
    assert tool(tmp_path, small(15))["plan"] == tool(tmp_path, small(None))["plan"]


@pytest.mark.parametrize("foreign", [15, 10, None])
def test_contract_majors_has_foreign_language(tmp_path, foreign):
    from fastapi.testclient import TestClient

    from advisor.api import create_app

    client = TestClient(create_app(written(tmp_path, small(foreign))))
    (major,) = client.get("/majors").json()["majors"]
    assert "foreign_language" in major and major["foreign_language"] == foreign
