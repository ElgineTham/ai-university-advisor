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
