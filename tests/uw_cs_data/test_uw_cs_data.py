"""Black-box tests for specs/uw-cs-catalog-data.md (AC-1 .. AC-22)."""
import datetime
import json
import re
from urllib.parse import urlparse

import pytest

from advisor.planner import load_catalog, make_plan
from real_catalog import (REAL_PATH, REPORT_PATH, closure, cs_course_ids, listed, real_data,
                          real_files)

JSON_PATH = REAL_PATH

ID_RE = re.compile(r"^[A-Z]+( [A-Z]+)* \d{3}$")
URL_RE = re.compile(r"https?://\S+")
STATUSES = {"OK", "FIXED", "UNVERIFIABLE"}


S3_PREFIX = "https://s3-us-west-2.amazonaws.com/www-cse-public/"


def allowed_url(url):
    """Shared URL rule from the spec (used by AC-2, AC-4, AC-12, AC-14)."""
    if not isinstance(url, str):
        return False
    try:
        p = urlparse(url)
        host = p.hostname or ""
    except ValueError:
        return False
    if p.scheme == "https" and (host == "washington.edu" or host.endswith(".washington.edu")):
        return True
    return url.startswith(S3_PREFIX) and p.path.endswith(".pdf")


def _no_dups(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError(f"duplicate key: {k!r}")
        d[k] = v
    return d


@pytest.fixture(scope="module")
def raw():
    assert JSON_PATH.exists(), f"missing {JSON_PATH}"
    return real_data()


@pytest.fixture(scope="module")
def courses(raw):
    return raw["courses"]


@pytest.fixture(scope="module")
def report():
    assert REPORT_PATH.exists(), f"missing {REPORT_PATH}"
    return REPORT_PATH.read_text(encoding="utf-8")


def _section(text, heading):
    out, inside = [], False
    for ln in text.splitlines():
        if ln.strip() == heading:
            inside = True
            continue
        if inside and ln.startswith("## "):
            break
        if inside:
            out.append(ln)
    return out


def _rows(report):
    """Return list of (course, status, notes, source) from the Courses table."""
    rows = []
    header_seen = False
    for ln in _section(report, "## Courses"):
        s = ln.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if not header_seen:
            assert cells == ["Course", "Status", "Notes", "Source"], f"bad header: {cells}"
            header_seen = True
            continue
        if all(re.fullmatch(r":?-+:?", c) for c in cells):
            continue
        assert len(cells) == 4, f"row does not have 4 cells: {ln!r}"
        rows.append(tuple(cells))
    assert header_seen, "Courses table header not found"
    return rows


# ---------------- AC-1 ----------------
def test_ac01_json_exists_utf8_and_loads():
    assert JSON_PATH.exists(), f"missing {JSON_PATH}"
    for path in real_files():
        json.loads(path.read_bytes().decode("utf-8"))
    load_catalog(JSON_PATH)
    load_catalog(str(JSON_PATH))


# ---------------- AC-2 ----------------
@pytest.mark.parametrize("url,ok", [
    ("https://www.cs.washington.edu/x", True),
    ("https://s3-us-west-2.amazonaws.com/www-cse-public/ugrad/a.pdf", True),
    ("http://www.washington.edu/x", False),
    ("https://evilwashington.edu/x", False),
    ("https://s3-us-west-2.amazonaws.com/other-bucket/a.pdf", False),
    ("https://s3-us-west-2.amazonaws.com/www-cse-public/a.html", False),
])
def test_ac02_allowed_url_helper(url, ok):
    assert allowed_url(url) is ok


def test_ac02_source_urls(raw):
    urls = raw["source"]["urls"]
    assert isinstance(urls, list) and urls, "source.urls must be a non-empty list"
    bad = [u for u in urls if not allowed_url(u)]
    assert not bad, f"bad source.urls: {bad}"


# ---------------- AC-3 ----------------
def test_ac03_fetched_date(raw):
    f = raw["source"]["fetched"]
    assert isinstance(f, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", f), f"bad format: {f!r}"
    d = datetime.date.fromisoformat(f)
    assert d <= datetime.date.today(), f"fetched {f} is in the future"


# ---------------- AC-4 ----------------
def test_ac04_course_sources(courses):
    bad = {cid: c.get("source") for cid, c in courses.items() if not allowed_url(c.get("source"))}
    assert not bad, f"courses with bad/missing source: {bad}"


# ---------------- AC-5 ----------------
def test_ac05_course_id_format(courses):
    bad = [cid for cid in courses if not ID_RE.match(cid)]
    assert not bad, f"bad course ids: {bad}"


# ---------------- AC-6 ----------------
def test_ac06_degree_name_and_all_of(raw):
    deg = raw["degree"]
    assert "Computer Science" in deg["name"]
    assert any(r.get("type") == "all_of" for r in deg["requirements"]), "no all_of requirement"


# ---------------- AC-7 ----------------
def test_ac07_no_orphans(raw, courses):
    """The folder now holds HCDE's courses too (specs/hcde-data.md): every course must be needed
    by CS or by HCDE, and CS still needs the same 103."""
    needed = set(cs_course_ids(raw))
    assert len(needed) == 103
    hcde = json.loads((REAL_PATH.parent / "hcde.json").read_text(encoding="utf-8"))["degree"]
    named = [c for r in hcde["requirements"] for c in r["courses"]]
    named += [c for p in hcde["admission"]["paths"] for r in p.get("requirements", [])
              for c in r["courses"]]
    # specs/econ-physics.md: or by Economics or Physics.
    for major in ("econ", "physics"):
        degree = json.loads((REAL_PATH.parent / f"{major}.json").read_text("utf-8"))["degree"]
        rules = degree["requirements"] + [r for p in degree["admission"]["paths"]
                                          for r in p.get("requirements", [])]
        named += [c for r in rules for c in r["courses"]]
        for point in degree["starting_points"]:
            for option in point["options"]:
                named += [option["course"], *option.get("done_by", [])]
    # specs/math-chem-bio.md: or by Mathematics, Chemistry or Biology (with their sequences).
    for major in ("math", "chemistry", "biology"):
        degree = json.loads((REAL_PATH.parent / f"{major}.json").read_text("utf-8"))["degree"]
        rules = degree["requirements"] + [r for p in degree["admission"]["paths"]
                                          for r in p.get("requirements", [])]
        named += [c for r in rules for c in listed(r)]
        for point in degree["starting_points"]:
            for option in point["options"]:
                named += [option["course"], *option.get("done_by", [])]
    needed |= closure(courses, named)
    orphans = sorted(set(courses) - needed)
    assert not orphans, f"orphan courses: {orphans}"


# ---------------- AC-8 ----------------
def test_ac08_new_student_plan(raw):
    cat = load_catalog(JSON_PATH)
    plan = make_plan(cat, "AU2026", "SP2030", completed=[], max_credits=18)
    need = raw["gen_ed"]["total_credits"]
    assert plan.total_credits >= need, f"plan {plan.total_credits} < gen_ed total {need}"


# ---------------- AC-9 ----------------
def test_ac09_report_headings(report):
    lines = [ln.strip() for ln in report.splitlines()]
    missing = [h for h in ("## Courses", "## Requirements", "## Not modeled") if h not in lines]
    assert not missing, f"missing headings: {missing}"


# ---------------- AC-10 ----------------
def test_ac10_one_row_per_course(courses, report):
    ids = [r[0] for r in _rows(report)]
    old = cs_course_ids()  # cs.verification.md covers the CS courses, not HCDE's
    dups = sorted({i for i in ids if ids.count(i) > 1})
    missing = sorted(set(old) - set(ids))
    extra = sorted(set(ids) - set(old))
    assert not dups, f"duplicate rows: {dups}"
    assert not missing, f"courses missing from report: {missing}"
    assert not extra, f"extra rows in report: {extra}"
    assert len(ids) == len(old) == 103


# ---------------- AC-11 ----------------
def test_ac11_statuses_valid(report):
    rows = _rows(report)
    assert rows, "no rows"
    bad = {r[0]: r[1] for r in rows if r[1] not in STATUSES}
    assert not bad, f"invalid statuses: {bad}"
    assert not [r[0] for r in rows if r[1] == "UNCHECKED"]


# ---------------- AC-12 ----------------
def test_ac12_notes_for_fixed_and_unverifiable(report):
    bad = [r[0] for r in _rows(report) if r[1] in ("FIXED", "UNVERIFIABLE") and not r[2]]
    assert not bad, f"FIXED/UNVERIFIABLE rows with empty Notes: {bad}"


def test_ac12_row_sources_allowed_url(report):
    bad = {r[0]: r[3] for r in _rows(report) if not allowed_url(r[3])}
    assert not bad, f"rows with bad Source: {bad}"


# ---------------- AC-13 ----------------
def test_ac13_credits_raw_integers(courses):
    bad = {}
    for cid, c in courses.items():
        cr = c.get("credits")
        if type(cr) is not int or not (1 <= cr <= 10):
            bad[cid] = cr
    assert not bad, f"bad credits: {bad}"


def test_ac13_no_self_prereq(courses):
    bad = [cid for cid, c in courses.items() if any(cid in g for g in c["prereqs"])]
    assert not bad, f"courses listing themselves as prereq: {bad}"


# ---------------- AC-14 ----------------
def _walk_strings(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for k, v in o.items():
            yield from _walk_strings(k)
            yield from _walk_strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk_strings(v)


def _bad_urls(strings):
    bad = []
    for s in strings:
        for u in URL_RE.findall(s):
            u = u.rstrip(".,;:)")
            if not allowed_url(u):
                bad.append(u)
    return bad


def test_ac14_json_urls_secure_and_uw(raw):
    bad = _bad_urls(_walk_strings(raw))
    assert not bad, f"bad URLs in JSON: {bad}"


def test_ac14_report_urls_secure_and_uw(report):
    bad = _bad_urls([report])
    assert not bad, f"bad URLs in report: {bad}"


# ---------------- AC-15 ----------------
def test_ac15_unverified_offered_default(courses):
    bad = {cid: c["offered"] for cid, c in courses.items()
           if c.get("offered_verified") is False and c["offered"] != ["AU", "WI", "SP"]}
    assert not bad, f"offered_verified false but offered not default: {bad}"


# ---------------- AC-16 ----------------
def test_ac16_no_duplicate_keys():
    assert JSON_PATH.exists(), f"missing {JSON_PATH}"
    assert len(real_files()) > 1, "no course files"
    for path in real_files():
        with open(path, encoding="utf-8") as f:
            json.load(f, object_pairs_hook=_no_dups)


def test_ac16_dup_detector_self_check():
    with pytest.raises(ValueError):
        json.loads('{"a":1,"a":2}', object_pairs_hook=_no_dups)


# ---------------- AC-17 ----------------
def test_ac17_gen_ed_object(raw):
    g = raw.get("gen_ed")
    assert isinstance(g, dict), "missing top-level gen_ed object"
    assert type(g.get("slot_credits")) is int and g["slot_credits"] == 5, g.get("slot_credits")
    t = g.get("total_credits")
    assert type(t) is int and 150 <= t <= 250, f"bad total_credits: {t!r}"
    cats = g.get("categories")
    assert isinstance(cats, list) and len(cats) >= 3, f"need >=3 categories, got {cats!r}"


def test_ac17_load_catalog_accepts_gen_ed(raw):
    assert "gen_ed" in raw, "missing gen_ed"
    load_catalog(JSON_PATH)


# ---------------- AC-18 ----------------
def _missing_gen_ed_codes(report_text, codes):
    """AC-18 rule: Requirements section needs a line starting '- Gen-ed X (' per code."""
    lines = [ln.rstrip() for ln in _section(report_text, "## Requirements")]
    return [c for c in codes if not any(ln.startswith(f"- Gen-ed {c} (") for ln in lines)]


def test_ac18_category_codes_in_requirements(raw, report):
    codes = [c["code"] for c in raw["gen_ed"]["categories"]]
    missing = _missing_gen_ed_codes(report, codes)
    assert not missing, f"missing '- Gen-ed X (' lines in Requirements for codes: {missing}"


_AC18_CODES = ["C", "RSN", "W", "A&H"]
_AC18_LINES = {
    "C": "- Gen-ed C (English Composition): 5 credits",
    "RSN": "- Gen-ed RSN (Reasoning): 5 credits",
    "W": "- Gen-ed W (Writing): 10 credits",
    "A&H": "- Gen-ed A&H (Arts and Humanities): 10 credits",
}


def _synthetic(drop=(), extra=(), other_section=()):
    body = [v for k, v in _AC18_LINES.items() if k not in drop]
    parts = ["# Report", "", "## Requirements", *body, *extra, "",
             "## Other", *other_section, "", "## Courses"]
    return "\n".join(parts) + "\n"


def test_ac18_selfcheck_all_present():
    assert _missing_gen_ed_codes(_synthetic(), _AC18_CODES) == []


def test_ac18_selfcheck_prose_does_not_satisfy_c():
    text = _synthetic(
        drop={"C"},
        extra=["- CSE core requirements", "- Core courses", "Covers C, RSN, W, A&H in prose"],
    )
    assert _missing_gen_ed_codes(text, _AC18_CODES) == ["C"]


def test_ac18_selfcheck_prose_does_not_satisfy_w():
    text = _synthetic(drop={"W"}, extra=["- Note: W is covered elsewhere"])
    assert _missing_gen_ed_codes(text, _AC18_CODES) == ["W"]


def test_ac18_selfcheck_line_in_other_section_ignored():
    text = _synthetic(drop={"C"}, other_section=[_AC18_LINES["C"]])
    assert _missing_gen_ed_codes(text, _AC18_CODES) == ["C"]


# ---------------- AC-19 ----------------
def test_ac19_some_course_has_tag(courses):
    tagged = [cid for cid, c in courses.items() if c.get("gen_ed", [])]
    assert tagged, "no course has a non-empty gen_ed list"


def test_ac19_tags_are_defined_codes(raw, courses):
    codes = {c["code"] for c in raw["gen_ed"]["categories"]}
    bad = {}
    for cid, c in courses.items():
        undefined = [t for t in c.get("gen_ed", []) if t not in codes]
        if undefined:
            bad[cid] = undefined
    assert not bad, f"courses with undefined gen_ed tags (defined: {sorted(codes)}): {bad}"


# ---------------- AC-20 ----------------
def test_ac20_catalog_gen_ed_names(raw):
    cat = load_catalog(JSON_PATH)
    expected = [c["code"] for c in raw["gen_ed"]["categories"]]
    assert list(cat.gen_ed_names) == expected


# ---------------- AC-21 ----------------
AREAS = ("A&H", "SSc", "NSc")


def _aoi_tag_problems(courses):
    """Return {course_id: problem} for violations of the AC-21 tag rule."""
    bad = {}
    for cid, c in courses.items():
        tags = c.get("gen_ed", [])
        has_area = any(t in AREAS for t in tags)
        has_aoi = "AoI" in tags
        if has_area and not has_aoi:
            bad[cid] = "missing AoI"
        elif has_aoi and not has_area:
            bad[cid] = "AoI without A&H/SSc/NSc"
        elif has_aoi and tags.count("AoI") != 1:
            bad[cid] = "AoI appears more than once"
        elif has_aoi and tags[-1] != "AoI":
            bad[cid] = "AoI not last"
    return bad


def test_ac21_aoi_category(raw):
    cats = raw["gen_ed"]["categories"]
    aoi = [c for c in cats if c.get("code") == "AoI"]
    assert len(aoi) == 1, f"expected exactly one AoI category, got {aoi}"
    assert aoi[0]["credits"] == 15 and type(aoi[0]["credits"]) is int, aoi[0]
    assert aoi[0]["name"] == "Areas of Inquiry (any of A&H, SSc, NSc)", aoi[0]
    codes = [c["code"] for c in cats]
    assert codes.count("NSc") == 1, codes
    assert codes.index("AoI") == codes.index("NSc") + 1, f"AoI must follow NSc: {codes}"


def test_ac21_course_tag_rule(courses):
    bad = _aoi_tag_problems(courses)
    assert not bad, f"courses violating AoI tag rule: {bad}"


@pytest.mark.parametrize(
    "tags,ok",
    [
        (["NSc", "RSN"], False),
        (["RSN", "AoI"], False),
        (["NSc", "AoI", "RSN"], False),
        (["A&H", "AoI"], True),
        (["A&H", "AoI", "AoI"], False),
        (["SSc", "RSN", "AoI"], True),
        (["RSN"], True),
        ([], True),
    ],
)
def test_ac21_tag_rule_selfcheck(tags, ok):
    assert (not _aoi_tag_problems({"X 100": {"gen_ed": tags}})) == ok


# ---------------- AC-22 ----------------
def test_ac22_aoi_coverage_and_slot(raw, courses):
    plan = make_plan(load_catalog(JSON_PATH), "AU2026", "SP2030", completed=[], max_credits=18)
    planned = [cid for q in plan.quarters for cid in q.courses]
    slots = [s for q in plan.quarters for s in q.slots]
    assert len(planned) == len(set(planned)), "course planned twice"
    course_credits = sum(
        courses[cid]["credits"]
        for cid in planned
        if any(t in AREAS for t in courses[cid].get("gen_ed", []))
    )
    slot_credits = 5 * sum(1 for s in slots if s in AREAS + ("AoI",))
    coverage = course_credits + slot_credits
    assert coverage >= 75, (
        f"AoI coverage {coverage} < 75 (courses {course_credits}, slots {slot_credits})"
    )
    assert "AoI" in slots, f"no AoI slot in plan; slots: {slots}"
