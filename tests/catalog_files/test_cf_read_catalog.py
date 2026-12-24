"""The contract of advisor.catalog_files.read_catalog: AC-6 (read_catalog part), AC-7, AC-8."""
import glob
import inspect
import json
import os
from pathlib import Path

import pytest

from advisor.catalog_files import read_catalog
from advisor.planner import CatalogError, parse_catalog
from cf_helpers import (COURSES, DEGREE_PARTS, FILES, course_file, dump, make_split, single_data,
                        snapshot)


# ---------------------------------------------------------------- contract

def test_contract_signature():
    assert list(inspect.signature(read_catalog).parameters) == ["path"]


def test_contract_accepts_str_and_pathlike_and_returns_dict(tmp_path):
    path = make_split(tmp_path)

    class Like(os.PathLike):
        def __fspath__(self):
            return str(path)

    results = [read_catalog(str(path)), read_catalog(path), read_catalog(Like())]
    for got in results:
        assert type(got) is dict
        assert got == single_data()


def test_contract_split_result_has_the_old_key_and_course_order(tmp_path):
    got = read_catalog(make_split(tmp_path))
    assert list(got) == ["source", "degree", "courses", "gen_ed"]
    assert list(got["courses"]) == list(COURSES)
    assert json.dumps(got, ensure_ascii=False) == json.dumps(single_data(), ensure_ascii=False)


def test_contract_reads_only_and_is_repeatable(tmp_path):
    path = make_split(tmp_path)
    before = snapshot(tmp_path)
    first = read_catalog(path)
    first["courses"].clear()  # a caller's change must not show up in the next read
    assert read_catalog(path) == single_data()
    assert snapshot(tmp_path) == before


# ---------------------------------------------------------------- returned as it is

def test_single_file_is_returned_as_is_even_next_to_a_courses_folder(tmp_path):
    data = single_data()
    data["courses"] = dict(reversed(list(data["courses"].items())))  # not sorted on purpose
    data["extra"] = 1
    make_split(tmp_path)
    (tmp_path / "courses" / "cse.json").write_text("{broken", encoding="utf-8")
    path = dump(tmp_path / "degrees" / "single.json", data)
    got = read_catalog(path)
    assert json.dumps(got) == json.dumps(data)


@pytest.mark.parametrize("content", [
    {"courses": "nope", "degree": {}},
    {"courses": {}},
    {},
    {"source": {}, "gen_ed": {}},
    [],
    [{"degree": 1}],
    "text",
    5,
    None,
])
def test_other_content_is_returned_as_is_and_callers_reject_it(tmp_path, content):
    make_split(tmp_path)
    path = dump(tmp_path / "degrees" / "other.json", content)
    got = read_catalog(path)
    assert got == content and type(got) is type(content)
    with pytest.raises(CatalogError):
        parse_catalog(got)


# ---------------------------------------------------------------- AC-7

def test_ac7_departments_with_a_space(tmp_path):
    got = read_catalog(make_split(tmp_path))["courses"]
    assert got["CHEM E 476"] == COURSES["CHEM E 476"]
    assert got["E E 215"] == COURSES["E E 215"]


def test_ac7_other_files_and_subfolders_are_ignored(tmp_path):
    path = make_split(tmp_path)
    folder = tmp_path / "courses"
    (folder / "README.md").write_text("# notes", encoding="utf-8")
    (folder / "notes.txt").write_text("{broken", encoding="utf-8")
    (folder / "cse.json.bak").write_text("{broken", encoding="utf-8")
    dump(folder / "old" / "bio.json", {"BIO 100": COURSES["PHIL 120"]})
    assert read_catalog(path) == single_data()


@pytest.mark.parametrize("degree_dir", ["degrees", "programs"])
def test_ac7_degree_file_elsewhere_uses_its_own_courses_folder(tmp_path, monkeypatch, degree_dir):
    # A decoy where the real layout would be, relative to the working directory.
    decoy = tmp_path / "cwd"
    dump(decoy / "data" / "courses" / "bio.json", {"BIO 100": COURSES["PHIL 120"]})
    dump(decoy / "courses" / "bio.json", {"BIO 100": COURSES["PHIL 120"]})
    monkeypatch.chdir(decoy)
    path = make_split(tmp_path / "deep" / "er", degree_dir=degree_dir)
    dump(path.parent / "courses" / "bio.json", {"BIO 100": COURSES["PHIL 120"]})  # wrong folder
    assert read_catalog(path) == single_data()


@pytest.mark.parametrize("cwd, given", [
    ("degrees", "x.json"),
    ("degrees", "./x.json"),
    (".", "degrees/x.json"),
    ("courses", "../degrees/x.json"),
])
def test_ac7_relative_paths_do_not_depend_on_the_working_directory(tmp_path, monkeypatch, cwd,
                                                                   given):
    make_split(tmp_path)
    monkeypatch.chdir(tmp_path / cwd)
    assert read_catalog(given) == single_data()


@pytest.mark.parametrize("order", [list(FILES), list(reversed(list(FILES))),
                                   ["math.json", "chem_e.json", "phil.json", "e_e.json",
                                    "cse.json"]])
def test_ac7_creation_order_of_files_does_not_matter(tmp_path, order):
    got = read_catalog(make_split(tmp_path, order=order))
    assert list(got["courses"]) == list(COURSES)


@pytest.mark.parametrize("reverse", [False, True])
def test_ac7_listing_order_does_not_matter(tmp_path, monkeypatch, reverse):
    path = make_split(tmp_path)

    def ordered(real):
        def wrapper(*args, **kwargs):
            return sorted(real(*args, **kwargs), key=str, reverse=reverse)
        return wrapper

    for owner, name in ((Path, "glob"), (Path, "iterdir"), (glob, "glob"), (os, "listdir")):
        monkeypatch.setattr(owner, name, ordered(getattr(owner, name)))
    got = read_catalog(path)
    assert list(got["courses"]) == list(COURSES)


def test_ac7_ids_are_sorted_even_if_a_file_is_not(tmp_path):
    path = make_split(tmp_path)
    content = course_file("cse.json")
    dump(tmp_path / "courses" / "cse.json", {k: content[k] for k in ["CSE 143", "CSE 142"]})
    assert list(read_catalog(path)["courses"]) == list(COURSES)


# ---------------------------------------------------------------- AC-8

def test_ac8_unmentioned_course_still_loads(tmp_path):
    named = [c for r in DEGREE_PARTS["degree"]["requirements"] for c in r["courses"]]
    assert "PHIL 120" not in named
    got = read_catalog(make_split(tmp_path))
    assert got["courses"]["PHIL 120"] == COURSES["PHIL 120"]
    assert parse_catalog(got).unlocks("PHIL 120") == []


# ---------------------------------------------------------------- AC-6

def _write(base, rel, raw):
    p = base / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(raw)


def _empty_courses(base):
    for f in (base / "courses").iterdir():
        f.unlink()


def _missing_courses(base):
    _empty_courses(base)
    (base / "courses").rmdir()


def _only_markdown(base):
    _empty_courses(base)
    (base / "courses" / "readme.md").write_text("x", encoding="utf-8")


def _one(cid):
    return {cid: COURSES["PHIL 120"]}


def _duplicate(base):
    # A course in two files: cse.json is right, math.json repeats it.
    content = dict(course_file("math.json"), **{"CSE 142": COURSES["CSE 142"]})
    dump(base / "courses" / "math.json", content)


# name -> (damage to a good split tree, the message must name one of these)
ERRORS = {
    "degree_invalid_json": (lambda b: _write(b, "degrees/x.json", b"{not json"), ["x.json"]),
    "degree_invalid_utf8": (lambda b: _write(b, "degrees/x.json", b'{"degree": "\xff"}'),
                            ["x.json"]),
    "course_invalid_json": (lambda b: _write(b, "courses/cse.json", b"{not json"), ["cse.json"]),
    "course_empty_file": (lambda b: _write(b, "courses/cse.json", b""), ["cse.json"]),
    "course_invalid_utf8": (lambda b: _write(b, "courses/cse.json", b'{"CSE 142": "\xff"}'),
                            ["cse.json"]),
    "courses_folder_missing": (_missing_courses, ["x.json", "courses"]),
    "courses_folder_empty": (_empty_courses, ["x.json", "courses"]),
    "courses_folder_without_json": (_only_markdown, ["x.json", "courses"]),
    "course_file_is_list": (lambda b: dump(b / "courses" / "cse.json", []), ["cse.json"]),
    "course_file_is_string": (lambda b: dump(b / "courses" / "cse.json", "x"), ["cse.json"]),
    "course_file_is_number": (lambda b: dump(b / "courses" / "cse.json", 3), ["cse.json"]),
    "course_file_is_null": (lambda b: dump(b / "courses" / "cse.json", None), ["cse.json"]),
    "wrong_department": (lambda b: dump(b / "courses" / "bio.json", _one("ART 100")),
                         ["bio.json"]),
    "space_department_without_the_part": (
        lambda b: dump(b / "courses" / "chem.json", _one("CHEM E 100")), ["chem.json"]),
    "space_department_without_underscore": (
        lambda b: dump(b / "courses" / "ae.json", _one("A E 100")), ["ae.json"]),
    "plain_department_in_longer_file": (
        lambda b: dump(b / "courses" / "bio_e.json", _one("BIO 100")), ["bio_e.json"]),
    "one_wrong_course_among_right_ones": (
        lambda b: dump(b / "courses" / "cse.json",
                       dict(course_file("cse.json"), **_one("ART 100"))), ["cse.json"]),
    "course_in_two_files": (_duplicate, ["math.json", "cse.json"]),
}


def broken_tree(base, case):
    """A split catalog with one error in it. Returns (degree path, acceptable names)."""
    path = make_split(base)
    damage, names = ERRORS[case]
    damage(Path(base))
    return path, names


@pytest.mark.parametrize("case", list(ERRORS))
def test_ac6_read_catalog_raises_catalog_error_naming_the_file(tmp_path, case):
    path, names = broken_tree(tmp_path / "tree", case)
    before = snapshot(tmp_path)
    with pytest.raises(CatalogError) as ei:
        read_catalog(path)
    # Look for file names only after removing the temp folder, whose name contains the case name.
    message = str(ei.value).replace(str((tmp_path / "tree").resolve()), "")
    message = message.replace(str(tmp_path / "tree"), "")
    assert any(n in message for n in names), (names, str(ei.value))
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("raw", [b"{not json", b'{"courses": "\xff"}', b""])
def test_ac6_bad_single_file(tmp_path, raw):
    path = tmp_path / "single-bad.json"
    path.write_bytes(raw)
    with pytest.raises(CatalogError) as ei:
        read_catalog(path)
    assert "single-bad.json" in str(ei.value)


def test_ac6_missing_path_stays_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_catalog(tmp_path / "nope.json")
    with pytest.raises(FileNotFoundError):
        read_catalog(tmp_path / "degrees" / "nope.json")
    assert list(tmp_path.iterdir()) == []
