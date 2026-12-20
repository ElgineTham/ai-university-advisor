"""Shared fixtures for planner tests (spec: specs/planner-engine.md)."""
import copy

import pytest

MINI_DATA = {
    "courses": {
        "CSE 142": {"title": "Intro I", "credits": 4, "prereqs": [], "offered": ["AU", "WI", "SP", "SU"], "offered_verified": True},
        "CSE 143": {"title": "Intro II", "credits": 5, "prereqs": [["CSE 142"]], "offered": ["AU", "WI", "SP", "SU"], "offered_verified": True},
        "MATH 124": {"title": "Calc I", "credits": 5, "prereqs": [], "offered": ["AU", "WI", "SP"], "offered_verified": True},
        "MATH 125": {"title": "Calc II", "credits": 5, "prereqs": [["MATH 124"]], "offered": ["AU", "WI", "SP"], "offered_verified": True},
        "CSE 311": {"title": "Found I", "credits": 4, "prereqs": [["CSE 143"], ["MATH 125"]], "offered": ["AU", "WI", "SP"], "offered_verified": True},
        "CSE 332": {"title": "Data Abs", "credits": 4, "prereqs": [["CSE 311"]], "offered": ["AU", "WI", "SP"], "offered_verified": True},
        "CSE 344": {"title": "Data Mgmt", "credits": 4, "prereqs": [["CSE 143"]], "offered": ["AU", "WI", "SP"], "offered_verified": True},
        "CSE 421": {"title": "Algos", "credits": 3, "prereqs": [["CSE 332"]], "offered": ["AU"], "offered_verified": False},
    },
    "degree": {
        "name": "Mini CS",
        "requirements": [
            {"type": "all_of", "courses": ["CSE 311", "CSE 332"]},
            {"type": "n_of", "n": 1, "courses": ["CSE 421", "CSE 344"]},
        ],
    },
}

def _build_mini_ge():
    d = copy.deepcopy(MINI_DATA)
    d["courses"]["CSE 142"]["gen_ed"] = ["NSc", "A&H"]
    d["courses"]["MATH 124"]["gen_ed"] = ["NSc"]
    d["courses"]["MATH 125"]["gen_ed"] = ["NSc"]
    d["gen_ed"] = {
        "slot_credits": 5,
        "total_credits": 60,
        "categories": [
            {"code": "NSc", "name": "Natural Sciences", "credits": 10},
            {"code": "A&H", "name": "Arts and Humanities", "credits": 10},
            {"code": "DIV", "name": "Diversity", "credits": 5},
        ],
    }
    return d


MINI_GE_DATA = _build_mini_ge()

PRE4 = ["CSE 142", "CSE 143", "MATH 124", "MATH 125"]


def mini_data():
    """Fresh deep copy of the MINI fixture dict."""
    return copy.deepcopy(MINI_DATA)


def mini_ge_data():
    """Fresh deep copy of the MINI_GE fixture dict."""
    return copy.deepcopy(MINI_GE_DATA)


def mini_with_reqs(reqs):
    d = mini_data()
    d["degree"]["requirements"] = reqs
    return d


@pytest.fixture
def mini():
    from advisor.planner import parse_catalog

    return parse_catalog(mini_data())


@pytest.fixture
def mini_ge():
    from advisor.planner import parse_catalog

    return parse_catalog(mini_ge_data())
