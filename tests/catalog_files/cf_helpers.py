"""Small made-up catalogs for tests/catalog_files (spec: specs/split-course-data.md)."""
import copy
import json
from pathlib import Path

SRC = "https://example.edu/catalog"


def fake_embed(texts):
    """Offline and deterministic."""
    return [[1.0, float(len(t) % 7) + 1.0, float(len(t) % 11) + 1.0] for t in texts]


def _course(title, prereqs=(), gen_ed=()):
    return {"title": title, "credits": 4, "prereqs": [list(g) for g in prereqs],
            "offered": ["AU", "WI", "SP", "SU"], "offered_verified": True,
            "gen_ed": list(gen_ed), "source": SRC}


# Sorted by id. "PHIL 120" is named by no requirement and is no prerequisite (AC-8).
COURSES = {
    "CHEM E 476": _course("Reactors", [["MATH 124"]]),
    "CSE 142": _course("Intro I", gen_ed=["RSN"]),
    "CSE 143": _course("Intro II", [["CSE 142"]]),
    "E E 215": _course("Circuits", [["MATH 124"]]),
    "MATH 124": _course("Calculus \u2014 caf\u00e9"),
    "PHIL 120": _course("Logic"),
}

FILES = {
    "chem_e.json": ["CHEM E 476"],
    "cse.json": ["CSE 142", "CSE 143"],
    "e_e.json": ["E E 215"],
    "math.json": ["MATH 124"],
    "phil.json": ["PHIL 120"],
}

DEGREE_PARTS = {
    "source": {"urls": [SRC], "fetched": "2026-01-01"},
    "degree": {"name": "Split Degree", "requirements": [
        {"name": "Core", "type": "all_of",
         "courses": ["CSE 143", "CHEM E 476", "E E 215"]}]},
    "gen_ed": {"slot_credits": 5, "total_credits": 20,
               "categories": [{"code": "RSN", "name": "Reasoning", "credits": 5}]},
}


def single_data():
    """The whole catalog as one dict, keys in the old order."""
    return copy.deepcopy({"source": DEGREE_PARTS["source"], "degree": DEGREE_PARTS["degree"],
                          "courses": COURSES, "gen_ed": DEGREE_PARTS["gen_ed"]})


def course_file(name):
    return copy.deepcopy({cid: COURSES[cid] for cid in FILES[name]})


def dump(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def make_split(base, order=None, degree_dir="degrees"):
    """Write base/<degree_dir>/x.json and base/courses/*.json. Returns the degree path."""
    base = Path(base)
    for name in (order or list(FILES)):
        dump(base / "courses" / name, course_file(name))
    return dump(base / degree_dir / "x.json", copy.deepcopy(DEGREE_PARTS))


def snapshot(base):
    """Every file and folder under base, with contents and modification times."""
    return {str(p.relative_to(base)): (p.read_bytes(), p.stat().st_mtime_ns) if p.is_file() else None
            for p in sorted(Path(base).rglob("*"))}


def empty_inputs(base):
    """A descriptions file and an empty sources folder for Toolbox and ingest."""
    base = Path(base)
    desc = dump(base / "inputs" / "desc.json", {})
    sources = base / "inputs" / "sources"
    sources.mkdir(exist_ok=True)
    return desc, sources


def ingest(catalog_path, base, tag="run"):
    """build_index with the fake embedder. Returns (report, manifest path, db path)."""
    from advisor.knowledge.ingest import build_index

    desc, sources = empty_inputs(base)
    out = Path(base) / f"out-{tag}"
    manifest, db = out / "chunks.jsonl", out / "db"
    report = build_index(catalog_path, desc, sources, db, manifest,
                         embed=fake_embed, embedder_name="fake-cf")
    return report, manifest, db


PLAN = {"start": "AU2026", "graduate_by": "AU2028"}


def four_callers(catalog_path, base, tag):
    """What each of the four callers produces from the catalog at `catalog_path`."""
    from fastapi.testclient import TestClient

    from advisor.api import create_app
    from advisor.planner import load_catalog, make_plan
    from advisor.tools import Toolbox

    cat = load_catalog(catalog_path)
    desc, _ = empty_inputs(base)
    tb = Toolbox(catalog_path=catalog_path, descriptions_path=desc)
    client = TestClient(create_app(catalog_path))
    ids = list(COURSES)

    def tool(name, inp):
        res = tb.run(name, inp)
        assert res.ok is True, (name, inp, res.content)
        return res.content

    def get(url):
        res = client.get(url)
        assert res.status_code == 200, (url, res.text)
        return res.json()

    posted = client.post("/plan", json=PLAN)
    assert posted.status_code == 200, posted.text
    report, manifest, _ = ingest(catalog_path, base, tag)
    return {
        "planner": (cat.degree_name, {c: cat.unlocks(c) for c in ids},
                    make_plan(cat, PLAN["start"], PLAN["graduate_by"]).to_dict()),
        "api": (get("/health"), {c: get(f"/courses/{c}") for c in ids}, posted.json()),
        "toolbox": ({c: tool("get_course", {"course_id": c}) for c in ids},
                    {c: tool("get_unlocks", {"course_id": c}) for c in ids},
                    tool("make_plan", dict(PLAN, total_credits_earned=None))),
        "ingest": (report.course_cards, report.total, manifest.read_bytes()),
    }
