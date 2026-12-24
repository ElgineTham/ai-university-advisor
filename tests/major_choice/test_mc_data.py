"""Section 1: the new degree fields, `advisor.majors`, AC-16."""
import dataclasses

import pytest

from advisor.planner import CatalogError

from mc_helpers import (CS_EXAMPLES, CS_PATH, HCDE_EXAMPLES, HCDE_PATH, MAJOR_EXTRA_FIELDS,
                        client, load_major_of, majors_mod, mini, raw, write)

FIELDS = {
    "cs": dict(id="cs", short="CS", title="Computer Science", audience="Allen School CS B.S.",
               adviser="an Allen School academic adviser",
               advising_label="Contact Allen School advising",
               advising_url="https://www.cs.washington.edu/academics/undergraduate/advising/",
               examples=tuple(CS_EXAMPLES), draft=False, has_starting_points=True),
    "hcde": dict(id="hcde", short="HCDE", title="Human Centered Design & Engineering",
                 audience="HCDE B.S.", adviser="an HCDE academic adviser",
                 advising_label="Contact HCDE advising",
                 advising_url="https://www.hcde.washington.edu/advising",
                 examples=tuple(HCDE_EXAMPLES), draft=True, has_starting_points=False),
}


@pytest.mark.parametrize("mid,path", [("cs", CS_PATH), ("hcde", HCDE_PATH)])
def test_contract_degree_file_has_the_new_fields(mid, path):
    degree, want = raw(path)["degree"], FIELDS[mid]
    for key in ("id", "short", "title", "audience", "adviser"):
        assert degree[key] == want[key], key
    assert degree["advising"] == {"label": want["advising_label"], "url": want["advising_url"]}
    assert degree["examples"] == list(want["examples"])
    if mid == "cs":
        assert "draft" not in degree
    else:
        assert degree["draft"] is True


@pytest.mark.parametrize("mid,path", [("cs", CS_PATH), ("hcde", HCDE_PATH)])
def test_contract_load_major_real(mid, path):
    major = load_major_of(path)
    assert isinstance(major, majors_mod().Major)
    assert {k: getattr(major, k) for k in FIELDS[mid]} == FIELDS[mid]
    assert isinstance(major.examples, tuple)


def test_contract_major_is_a_frozen_dataclass_with_exactly_the_fields():
    cls = majors_mod().Major
    assert dataclasses.is_dataclass(cls)
    assert {f.name for f in dataclasses.fields(cls)} == set(FIELDS["cs"]) | MAJOR_EXTRA_FIELDS
    major = load_major_of(CS_PATH)
    with pytest.raises(dataclasses.FrozenInstanceError):
        major.short = "X"


def test_contract_missing_fields_fall_back_to_the_cs_values():
    data = mini()
    before = repr(data)
    major = majors_mod().load_major(data)
    want = dict(FIELDS["cs"], has_starting_points=False)
    assert {k: getattr(major, k) for k in want} == want
    assert repr(data) == before, "load_major changed its input"


@pytest.mark.parametrize("given", list(FIELDS["hcde"].keys() - {
    "has_starting_points", "advising_label", "advising_url", "draft"}))
def test_contract_one_given_field_leaves_the_rest_cs(given):
    value = FIELDS["hcde"][given]
    value = list(value) if given == "examples" else value
    major = majors_mod().load_major(mini(**{given: value}))
    assert getattr(major, given) == FIELDS["hcde"][given]
    for key, cs_value in FIELDS["cs"].items():
        if key not in (given, "has_starting_points"):
            assert getattr(major, key) == cs_value, key


BAD_FIELDS = [
    {"id": 5}, {"short": 5}, {"title": ["T"]}, {"audience": None}, {"adviser": {}},
    {"advising": "https://x"}, {"advising": {"label": 5, "url": "u"}},
    {"advising": {"label": "l", "url": 5}}, {"examples": "one"}, {"examples": [1]},
    {"draft": "yes"}, {"draft": 1},
]


@pytest.mark.parametrize("bad", BAD_FIELDS, ids=repr)
def test_ac16_a_field_of_the_wrong_type_is_a_catalog_error(bad, tmp_path):
    with pytest.raises(CatalogError):
        majors_mod().load_major(mini(**bad))
    with pytest.raises(CatalogError):
        client(write(tmp_path, mini(**bad)))


@pytest.mark.parametrize("ids", [("x", "x"), (None, None), (None, "cs")], ids=repr)
def test_ac16_two_degree_files_with_the_same_id_are_a_catalog_error(ids, tmp_path):
    paths = [write(tmp_path, mini(**({"id": i} if i else {})), f"{n}.json")
             for n, i in enumerate(ids)]
    with pytest.raises(CatalogError):
        client(paths)


def test_ac16_the_same_real_file_twice():
    with pytest.raises(CatalogError):
        client([CS_PATH, CS_PATH])


def test_contract_toolbox_major_is_its_catalogs():
    from advisor.tools import Toolbox

    for path in (CS_PATH, HCDE_PATH):
        assert Toolbox(catalog_path=path).major == load_major_of(path)
    assert Toolbox().major.id == "cs"
