"""specs/own-courses.md AC-11 and AC-13: CS and HCDE give the answers recorded from the code before
the change (oc_recorded.json.gz, made by oc_record.py from commit 1c5b0ff).

specs/econ-physics.md section 5b and AC-39: every request without a completed honors course must
get the identical answer. Only a request with one may differ.

specs/math-chem-bio.md, section 5 and AC-26: CHEM 143 and 145 count as CHEM 142 now. A request with
one of them completed may differ only if the answer without those two labels is the recorded one."""
import copy
import gzip
import json
from functools import lru_cache
from pathlib import Path

import pytest

from advisor.catalog_files import read_catalog
from advisor.planner import parse_catalog
from oc_record import OUT, answer, completed_pool, digest
from real_catalog import ROOT

RECORDED = json.loads(gzip.decompress(Path(OUT).read_bytes()))["majors"]
MAJORS = ["cs", "hcde"]
HONORS_COURSES = {f"MATH {n}" for n in (134, 135, 136)} | {f"PHYS {n}" for n in (141, 142, 143)}


def has_completed_honors(request):
    """Whether the student completed an honors course, however its id is written."""
    done = request.get("completed")
    return isinstance(done, list) and any(
        isinstance(c, str) and " ".join(c.split()).upper() in HONORS_COURSES for c in done)


CHEM_LABELLED = ("CHEM 143", "CHEM 145")


def has_completed_chem_label(request):
    done = request.get("completed")
    return isinstance(done, list) and any(
        isinstance(c, str) and " ".join(c.split()).upper() in CHEM_LABELLED for c in done)


def without_chem_labels(content):
    content = copy.deepcopy(content)
    for cid in CHEM_LABELLED:
        content["courses"].get(cid, {}).pop("counts_as", None)
    return content


@lru_cache(maxsize=None)
def real(major):
    return json.dumps(read_catalog(ROOT / "data" / "degrees" / f"{major}.json"))


def differences(major, content):
    catalog = parse_catalog(content)
    rec = RECORDED[major]
    bad = []
    for i, (request, expected) in enumerate(zip(rec["requests"], rec["sha256"], strict=True)):
        actual = answer(catalog, request)
        if digest(actual) != expected:
            bad.append((i, request, rec["full"].get(str(i)), actual))
    return bad


def explained_by_chem_label(major, content, bad):
    """The indices of the differences that go away without the labels of CHEM 143 and 145."""
    rows = [b for b in bad if has_completed_chem_label(b[1])]
    if not rows:
        return set()
    catalog = parse_catalog(without_chem_labels(content))
    out = {i for i, request, _, _ in rows
           if digest(answer(catalog, request)) == RECORDED[major]["sha256"][i]}
    print(f"\nAC-26 {major}: {len(out)} recorded answers differ because of CHEM 143/145: "
          f"{sorted(out)}")
    return out


def check(major, bad, content):
    """Fail if a request without a completed honors course got another answer."""
    explained = explained_by_chem_label(major, content, bad)
    bad = [b for b in bad if not has_completed_honors(b[1]) and b[0] not in explained]
    if not bad:
        return
    i, request, expected, actual = next((b for b in bad if b[2] is not None), bad[0])
    total = sum(not has_completed_honors(r) for r in RECORDED[major]["requests"])
    pytest.fail(f"{major}: {len(bad)} of {total} answers without a completed honors course differ.\n"
                f"request {i}: {json.dumps(request)}\nbefore: {expected or '(only its hash)'}\n"
                f"after:  {actual}", pytrace=False)


@pytest.mark.parametrize("major", MAJORS)
def test_ac11_every_answer_is_byte_for_byte_the_same(major):
    content = json.loads(real(major))
    check(major, differences(major, content), content)


@pytest.mark.parametrize("major", MAJORS)
def test_ac13_own_courses_false_everywhere_changes_no_answer(major):
    content = json.loads(real(major))
    assert content["degree"]["requirements"]
    for req in content["degree"]["requirements"]:
        req["own_courses"] = False
    check(major, differences(major, content), content)


def test_ac11_which_requests_have_a_completed_honors_course():
    for done in (["MATH 134"], ["CSE 121", " phys   143 "], ["math 136"]):
        assert has_completed_honors({"completed": done}), done
    for done in ([], ["MATH 124", "PHYS 121"], ["MATH 137", "PHYS 144"], [134], "MATH 134"):
        assert not has_completed_honors({"completed": done}), done
    assert not has_completed_honors({})


@pytest.mark.parametrize("major", MAJORS)
def test_ac11_most_recorded_requests_must_be_identical(major):
    assert sum(not has_completed_honors(r) for r in RECORDED[major]["requests"]) >= 1200


@pytest.mark.parametrize("major", MAJORS)
def test_ac11_cs_and_hcde_have_no_labels(major):
    degree = json.loads(real(major))["degree"]
    reqs = list(degree["requirements"])
    for path in degree.get("admission", {}).get("paths", []):
        reqs += path.get("requirements", [])
    assert not any("own_courses" in r for r in reqs)


@pytest.mark.parametrize("major", MAJORS)
def test_ac11_the_recording_has_at_least_2000_requests_and_many_plans(major):
    rec = RECORDED[major]
    total = len(rec["requests"])
    assert total == len(rec["sha256"]) >= 2000
    assert len({json.dumps(r, sort_keys=True) for r in rec["requests"]}) == total
    kinds = rec["kinds"]
    assert set(kinds) == {"plan", "InfeasiblePlanError", "InputError"}
    assert sum(kinds.values()) == total
    assert kinds["plan"] >= total // 2
    assert kinds["InfeasiblePlanError"] >= 200 and kinds["InputError"] >= 100
    assert len(rec["full"]) >= 80
    for i, text in rec["full"].items():
        assert digest(text) == rec["sha256"][int(i)]
    for text in rec["full"].values():
        out = json.loads(text)
        assert "plan" in out or (out["error"] and out["message"])


@pytest.mark.parametrize("major", MAJORS)
def test_ac11_every_listed_variation_occurs(major):
    requests = RECORDED[major]["requests"]
    content = json.loads(real(major))
    degree = content["degree"]

    def values(key):
        return {json.dumps(r[key], sort_keys=True) for r in requests if key in r}

    def count(test):
        return sum(1 for r in requests if test(r))

    assert len(values("start")) >= 8 and len(values("graduate_by")) >= 15
    assert len(values("max_credits")) >= 10
    assert count(lambda r: r.get("include_summer") is True) >= 300
    assert count(lambda r: r.get("completed")) >= 1000
    assert count(lambda r: not r.get("completed")) >= 100
    assert count(lambda r: r.get("completed_credits")) >= 300
    pool = set(completed_pool(content)[0])
    used = {x for r in requests if isinstance(r.get("completed"), list)
            for x in r["completed"] if isinstance(x, str)}
    assert pool <= used
    for point in degree.get("starting_points", []):
        for option in point["options"]:
            assert count(lambda r: r.get("starting_points") ==
                         {point["id"]: option["course"]}) >= 100
    for path in degree.get("admission", {}).get("paths", []):
        assert count(lambda r: r.get("admission") == path["id"]) >= 300
    if "admission" in degree:
        assert count(lambda r: "admission" not in r) >= 100


def test_ac11_cs_has_starting_points_and_hcde_has_three_admission_paths():
    assert len(json.loads(real("cs"))["degree"]["starting_points"][0]["options"]) == 3
    assert len(json.loads(real("hcde"))["degree"]["admission"]["paths"]) == 3
