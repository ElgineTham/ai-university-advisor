"""Fixtures and helpers shared by tests/corpus. No network, no real embedder."""
import hashlib
import json
from pathlib import Path

from advisor.knowledge.chunks import Chunk, load_source
from real_catalog import REAL_PATH

ROOT = Path(__file__).resolve().parents[2]
PY = ROOT / ".venv" / "bin" / "python"
REAL_CATALOG = REAL_PATH
REAL_KB = ROOT / "data" / "knowledge"
REAL_DESC = REAL_KB / "course_descriptions.json"
REAL_SOURCES = REAL_KB / "sources"
REAL_MANIFEST = REAL_KB / "chunks.jsonl"
REAL_VERIFICATION = REAL_KB / "verification.md"


def mini_cat():
    src = "https://example.edu/cse"

    def course(title, credits, prereqs, offered, gen_ed):
        return {"title": title, "credits": credits, "prereqs": prereqs,
                "offered": offered, "gen_ed": gen_ed, "source": src}

    return {
        "source": {"urls": ["https://example.edu/req"]},
        "degree": {"requirements": [
            {"name": "Intro", "type": "all_of", "courses": ["CSE 121", "CSE 122"]},
            {"name": "Theory", "type": "n_of", "n": 1, "courses": ["CSE 311"]},
            {"name": "Science", "type": "credits", "min": 5, "courses": ["PHYS 121"]},
        ]},
        "courses": {
            "CSE 121": course("Intro I", 4, [], ["AU", "WI", "SP", "SU"], []),
            "CSE 122": course("Intro II", 4, [["CSE 121"]], ["WI", "AU"], []),
            "CSE 311": course("Foundations of Computing I", 4,
                              [["CSE 122", "CSE 143"], ["MATH 126"]], ["SP"], ["RSN"]),
            "PHYS 121": course("Mechanics", 5, [], [], ["NSc", "AoI"]),
        },
        "gen_ed": {"slot_credits": 5, "total_credits": 180, "categories": [
            {"code": "RSN", "name": "Reasoning", "credits": 5},
            {"code": "NSc", "name": "Natural Sciences", "credits": 20},
            {"code": "AoI", "name": "Areas of Inquiry (any of A&H, SSc, NSc)", "credits": 15},
        ]},
    }


def mini_desc():
    return {"CSE 311": {"description": "  Logic and proofs. ",
                        "source": "https://example.edu/cse"}}


AC9_BODY = ("Intro para.\n\n# How to apply\nStep one.\n\nStep two.\n\n"
            "## Deadlines\nFeb 15.")


def front_matter(title="Admissions FAQ", source="https://example.edu/adm",
                 retrieved="2026-12-01", degrees="cs, all", body=AC9_BODY,
                 omit=(), extra=(), order=None):
    items = {"title": title, "source": source, "retrieved": retrieved, "degrees": degrees}
    keys = list(order or items)
    lines = ["---"]
    for k in keys:
        if k in omit:
            continue
        lines.append(f"{k}: {items[k]}")
    for k, v in extra:
        lines.append(f"{k}: {v}")
    lines.append("---")
    return "\n".join(lines) + "\n" + body + "\n"


def write_doc(directory, name="admissions-faq.md", **kw):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    p = directory / name
    p.write_text(front_matter(**kw), encoding="utf-8")
    return p


def load_doc(tmp_path, body, title="T", degrees="cs", name="admissions-faq.md"):
    p = write_doc(Path(tmp_path) / "docs", name=name, title=title,
                  degrees=degrees, body=body)
    return load_source(p)


def words(prefix, a, b):
    return " ".join(f"{prefix}{i}" for i in range(a, b + 1))


def fake_embed(texts):
    """Deterministic, offline, never the zero vector."""
    out = []
    for t in texts:
        h = hashlib.sha256(t.encode("utf-8")).digest()
        out.append([b / 255.0 + 0.01 for b in h[:8]])
    return out


def kw_embed(texts):
    out = []
    for t in texts:
        low = t.lower()
        if "logic" in low:
            out.append([1.0, 0.0, 0.0])
        elif "apply" in low:
            out.append([0.0, 1.0, 0.0])
        else:
            out.append([0.0, 0.0, 1.0])
    return out


def mk(id, text="some text", degrees=("cs",), type="prose", course_id=None,
       title="Title", source="https://example.edu/x"):
    return Chunk(id=id, text=text, title=title, source=source, type=type,
                 degrees=tuple(degrees), course_id=course_id)


def write_inputs(base, cat=None, desc=None, sources=True):
    """Write MINI inputs under base; returns kwargs for build_index (sans embed)."""
    base = Path(base)
    base.mkdir(parents=True, exist_ok=True)
    cat_p, desc_p, src_d = base / "cat.json", base / "desc.json", base / "sources"
    cat_p.write_text(json.dumps(cat if cat is not None else mini_cat()), encoding="utf-8")
    desc_p.write_text(json.dumps(desc if desc is not None else mini_desc()),
                      encoding="utf-8")
    src_d.mkdir(exist_ok=True)
    if sources:
        write_doc(src_d)
    return {"catalog_path": cat_p, "descriptions_path": desc_p, "sources_dir": src_d,
            "db_path": base / "db", "manifest_path": base / "chunks.jsonl"}
