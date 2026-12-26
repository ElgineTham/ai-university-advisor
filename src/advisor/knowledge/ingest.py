"""Full rebuild of the knowledge index, plus the CLI."""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from advisor.catalog_files import read_catalog
from advisor.majors import load_major
from advisor.planner import CatalogError, _courses_of

from .chunks import chunk_document, load_sources, make_structured_chunks
from .errors import IngestError, KnowledgeError, SourceError
from .store import ChunkStore


@dataclass(frozen=True)
class IngestReport:
    total: int
    course_cards: int
    requirements: int
    gen_ed: int
    prose: int
    sources: int
    embedder_name: str


def _load_json(path, what: str, error=SourceError):
    p = Path(path)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise error(f"{what} file not found: {p}")
    except (OSError, UnicodeDecodeError) as e:
        raise error(f"cannot read {what} file {p}: {e}")
    except json.JSONDecodeError as e:
        raise error(f"{what} file {p} is not valid JSON: {e}")


def _load_catalog(path):
    p = Path(path)
    try:
        return read_catalog(p)
    except FileNotFoundError:
        raise SourceError(f"catalog file not found: {p}")
    except OSError as e:
        raise SourceError(f"cannot read catalog file {p}: {e}")
    except CatalogError as e:
        raise SourceError(str(e)) from e


def _load_descriptions(path) -> dict:
    data = _load_json(path, "descriptions")
    name = Path(path).name
    if not isinstance(data, dict):
        raise SourceError(f"{name}: descriptions must be a JSON object")
    for cid, entry in data.items():
        if not isinstance(entry, dict):
            raise SourceError(f"{name}: malformed entry for {cid}")
        desc = entry.get("description")
        src = entry.get("source")
        if not isinstance(desc, str) or not desc.strip():
            raise SourceError(f"{name}: missing or empty description for {cid}")
        if not isinstance(src, str) or not src.startswith("https://"):
            raise SourceError(f"{name}: source for {cid} must start with https://")
    return data


def _used_courses(catalog: dict) -> dict:
    """The catalog's courses that its degree names, with all their prerequisites."""
    courses = catalog["courses"]
    degree = catalog["degree"]
    requirements = list(degree["requirements"])
    for path in (degree.get("admission") or {}).get("paths", []):
        requirements += path.get("requirements", [])
    todo = [cid for req in requirements for cid in _courses_of(req)]
    for point in degree.get("starting_points", []):
        for option in point["options"]:
            todo += [option["course"], *option["done_by"]]
    used = set()
    while todo:
        cid = todo.pop()
        if cid in courses and cid not in used:
            used.add(cid)
            todo += [p for group in courses[cid].get("prereqs") or [] for p in group]
    return {cid: c for cid, c in courses.items() if cid in used}


def _sibling_ids(paths: list) -> set:
    """The ids of the degree files that are in the same folders as `paths`."""
    ids = set()
    for folder in {Path(p).resolve().parent for p in paths}:
        for f in folder.glob("*.json"):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                if isinstance(data["degree"].get("id"), str):
                    ids.add(data["degree"]["id"])
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                continue  # not a degree file
    return ids


def build_index(
    catalog_path,
    descriptions_path,
    sources_dir,
    db_path,
    manifest_path,
    embed=None,
    embedder_name=None,
) -> IngestReport:
    paths = ([catalog_path] if isinstance(catalog_path, (str, os.PathLike))
             else list(catalog_path))
    if not paths:
        raise SourceError("no catalog files")
    catalogs, majors = [], []
    for path in paths:
        catalog = _load_catalog(path)
        if not isinstance(catalog, dict):
            raise SourceError(f"{Path(path).name}: catalog must be a JSON object")
        try:
            major = load_major(catalog).id
        except CatalogError as e:
            raise SourceError(f"{Path(path).name}: {e}") from e
        if major in majors:
            raise SourceError(f"two catalog files have the id {major!r}")
        catalogs.append(catalog)
        majors.append(major)
    descriptions = _load_descriptions(descriptions_path)
    structured = []
    for catalog in catalogs:
        structured += make_structured_chunks(
            {**catalog, "courses": _used_courses(catalog)}, descriptions)
    # A page may name a major that isn't loaded; such a page alone is left out.
    docs = load_sources(sources_dir, _sibling_ids(paths) | set(majors))
    docs = [d for d in docs if not {"all", *majors}.isdisjoint(d.degrees)]
    prose = []
    for doc in docs:
        prose.extend(chunk_document(doc))
    chunks = structured + prose
    seen = set()
    for c in chunks:
        if c.id in seen:
            raise IngestError(f"duplicate chunk id: {c.id}")
        seen.add(c.id)

    store = ChunkStore(db_path, embed=embed, embedder_name=embedder_name)
    store.reset()
    store.add(chunks)

    lines = [json.dumps(c.to_dict(), ensure_ascii=False, sort_keys=True) for c in chunks]
    manifest = Path(manifest_path)
    manifest.parent.mkdir(parents=True, exist_ok=True)
    tmp = manifest.with_name(manifest.name + ".tmp")
    tmp.write_bytes(("\n".join(lines) + "\n").encode("utf-8") if lines else b"")
    os.replace(tmp, manifest)

    def n(t):
        return sum(1 for c in chunks if c.type == t)

    return IngestReport(
        total=len(chunks),
        course_cards=n("course_card"),
        requirements=n("requirement"),
        gen_ed=n("gen_ed"),
        prose=n("prose"),
        sources=len(docs),
        embedder_name=store.embedder_name,
    )


def main(argv=None) -> int:
    root = Path(__file__).resolve().parents[3]
    ap = argparse.ArgumentParser(prog="python -m advisor.knowledge.ingest")
    ap.add_argument("--catalog", action="append",
                    help="degree file, repeatable (default: all in data/degrees)")
    ap.add_argument("--descriptions", default="data/knowledge/course_descriptions.json")
    ap.add_argument("--sources", default="data/knowledge/sources")
    ap.add_argument("--db", default="data/knowledge/chroma")
    ap.add_argument("--manifest", default="data/knowledge/chunks.jsonl")
    a = ap.parse_args(argv)

    def res(p):
        p = Path(p)
        return p if p.is_absolute() else root / p

    catalogs = ([res(c) for c in a.catalog] if a.catalog
                else sorted((root / "data" / "degrees").glob("*.json")))
    try:
        r = build_index(
            catalogs, res(a.descriptions), res(a.sources), res(a.db), res(a.manifest)
        )
    except KnowledgeError as e:
        print(str(e) or e.__class__.__name__, file=sys.stderr)
        return 1
    print(
        f"Indexed {r.total} chunks: {r.course_cards} course_card, {r.requirements} requirement, "
        f"{r.gen_ed} gen_ed, {r.prose} prose from {r.sources} sources (embedder: {r.embedder_name})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
