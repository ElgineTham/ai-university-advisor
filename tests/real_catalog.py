"""Where the tests find the real catalog, and how they load it (specs/split-course-data.md)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REAL_PATH = ROOT / "data" / "degrees" / "cs.json"
COURSES_DIR = ROOT / "data" / "courses"
REPORT_PATH = ROOT / "data" / "degrees" / "cs.verification.md"


def real_data():
    """The whole real catalog as one dict (a fresh copy on every call)."""
    from advisor.catalog_files import read_catalog

    return read_catalog(REAL_PATH)


def real_files():
    """Every file the real catalog is made of: the degree file, then the course files."""
    return [REAL_PATH, *sorted(COURSES_DIR.glob("*.json"))]


# specs/hcde-data.md adds HCDE's courses to the same folder. The 103 courses CS had before are
# exactly those CS needs: its requirements and their prerequisites (specs/uw-cs-catalog-data.md
# AC-7, no orphans). The SHA-256 tests prove that this subset is still the old data.
def listed(requirement):
    """The courses a requirement names. A `sequence` (specs/math-chem-bio.md, section 1; CS's
    mathematics requirement is one) names them in its options' slots."""
    if "courses" in requirement:
        return requirement["courses"]
    return list(dict.fromkeys(
        c for option in requirement["options"] for slot in option["slots"] for c in slot))


def before_math_sequence(requirements):
    """CS's requirements with the `mathematics` sequence of specs/math-chem-bio.md (section 4, "CS")
    turned back into the `all_of` of commit 4bb5066, so that tests of the old data can check that
    nothing else changed. tests/math_chem_bio checks the sequence itself."""
    import json
    import subprocess

    old = json.loads(subprocess.run(
        ["git", "-C", str(ROOT), "show", "4bb5066:data/degrees/cs.json"],
        check=True, capture_output=True).stdout.decode("utf-8"))["degree"]["requirements"]
    (math,) = [r for r in old if r["type"] == "all_of" and "MATH 208" in r["courses"]]
    assert [r.get("id") for r in requirements if r["type"] == "sequence"] == ["mathematics"]
    return [math if r["type"] == "sequence" else r for r in requirements]


def closure(courses, ids):
    """`ids` and every course named in their prerequisites, transitively."""
    seen, stack = set(), list(ids)
    while stack:
        cid = stack.pop()
        if cid not in seen:
            seen.add(cid)
            stack.extend(p for group in courses[cid]["prereqs"] for p in group)
    return seen


def cs_course_ids(data=None):
    """The ids of the courses CS had before HCDE, sorted."""
    data = data or real_data()
    named = [c for r in data["degree"]["requirements"] for c in listed(r)]
    return sorted(closure(data["courses"], named))


def cs_data():
    """real_data() with only the courses CS had before (`overlaps` still as it is now)."""
    data = real_data()
    keep = cs_course_ids(data)
    data["courses"] = {cid: data["courses"][cid] for cid in keep}
    return data
