"""Shared fixtures for API tests (spec: specs/planner-api.md)."""
import copy
import json
from pathlib import Path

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
C3 = ["CSE 311", "CSE 332", "CSE 344"]
REAL_PATH = Path(__file__).resolve().parents[2] / "data" / "uw_cs_bs.json"


def write_catalog(tmp_path, data, name="cat.json"):
    p = tmp_path / name
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


@pytest.fixture
def mini_data():
    return copy.deepcopy(MINI_DATA)


@pytest.fixture
def mini_path(tmp_path):
    return write_catalog(tmp_path, MINI_DATA, "mini.json")


@pytest.fixture
def mini_ge_path(tmp_path):
    return write_catalog(tmp_path, MINI_GE_DATA, "mini_ge.json")


def make_client(path):
    from fastapi.testclient import TestClient
    from advisor.api import create_app

    return TestClient(create_app(path))


@pytest.fixture
def mini(mini_path):
    return make_client(mini_path)


@pytest.fixture
def mini_ge(mini_ge_path):
    return make_client(mini_ge_path)
