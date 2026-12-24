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
    named = [c for r in data["degree"]["requirements"] for c in r["courses"]]
    return sorted(closure(data["courses"], named))


def cs_data():
    """real_data() with only the courses CS had before (`overlaps` still as it is now)."""
    data = real_data()
    keep = cs_course_ids(data)
    data["courses"] = {cid: data["courses"][cid] for cid in keep}
    return data
