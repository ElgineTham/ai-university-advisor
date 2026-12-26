"""Chunk model, structured chunks from the catalog, source documents and prose chunking."""

from __future__ import annotations

import datetime
import json
import re
from dataclasses import dataclass
from pathlib import Path

from advisor.majors import load_major
from advisor.planner import _courses_of

from .errors import SourceError

CHUNK_ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DEGREE_FILES = Path(__file__).resolve().parents[3] / "data" / "degrees"
_TYPES = ("course_card", "requirement", "gen_ed", "prose")
_TERMS = (("AU", "Autumn"), ("WI", "Winter"), ("SP", "Spring"), ("SU", "Summer"))


@dataclass(frozen=True)
class Chunk:
    id: str
    text: str
    title: str
    source: str
    type: str
    degrees: tuple
    course_id: str | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "text": self.text,
            "title": self.title,
            "source": self.source,
            "type": self.type,
            "degrees": list(self.degrees),
            "course_id": self.course_id,
        }


# ---------------------------------------------------------------- structured


def _prereq_text(prereqs) -> str:
    if not prereqs:
        return "None"
    wrap = len(prereqs) >= 2
    parts = []
    for group in prereqs:
        joined = " or ".join(group)
        if wrap and len(group) > 1:
            joined = f"({joined})"
        parts.append(joined)
    return " and ".join(parts)


def make_structured_chunks(catalog: dict, descriptions: dict) -> list[Chunk]:
    major = load_major(catalog)
    # CS ids have no prefix, so that they stay as they were.
    prefix = "" if major.id == "cs" else f"{major.id}-"
    tags = (major.id,)
    courses = catalog["courses"]
    categories = catalog["gen_ed"]["categories"]
    cat_names = {c["code"]: c["name"] for c in categories}
    req_source = catalog["source"]["urls"][0]

    unlocks: dict[str, set] = {}
    for cid, c in courses.items():
        for group in c.get("prereqs") or []:
            for p in group:
                if p in courses:
                    unlocks.setdefault(p, set()).add(cid)

    out: list[Chunk] = []
    for cid in sorted(courses):
        c = courses[cid]
        offered = c.get("offered") or []
        offered_text = ", ".join(n for code, n in _TERMS if code in offered) or "None"
        gen = "; ".join(cat_names.get(code, code) for code in (c.get("gen_ed") or [])) or "None"
        unl = ", ".join(sorted(unlocks.get(cid, ()))) or "None"
        lines = [
            f"{cid} {c['title']}",
            f"Credits: {c['credits']}",
            f"Prerequisites (prereqs): {_prereq_text(c.get('prereqs'))}",
            f"Unlocks: {unl}",
            f"Offered: {offered_text}",
            f"Gen-ed areas: {gen}",
        ]
        desc = descriptions.get(cid)
        if desc is not None:
            lines.append(f"Description: {str(desc['description']).strip()}")
        out.append(
            Chunk(
                id=prefix + cid.lower().replace(" ", "-") + "-card",
                text="\n".join(lines),
                title=f"{cid} {c['title']}",
                source=c["source"],
                type="course_card",
                degrees=tags,
                course_id=cid,
            )
        )

    for i, req in enumerate(catalog["degree"]["requirements"], start=1):
        if req["type"] == "all_of":
            rule = "Take all of these courses."
        elif req["type"] == "n_of":
            rule = f"Take {req['n']} of these courses."
        elif req["type"] == "credits":
            rule = f"Earn at least {req['min']} credits from these courses."
        elif req["type"] == "sequence":
            rule = ("Complete one whole sequence. Courses from different "
                    "sequences can't be combined.")
        else:
            raise ValueError(f"unknown requirement type: {req['type']!r}")
        heading = (f"{major.short} {major.degree_type} requirement: "
                   f"{req['name']}")
        lines = [heading, f"Rule: {rule}"]
        if req["type"] == "sequence":
            lines += [
                f"{o['label']}: "
                + ", ".join(" or ".join(slot) for slot in o["slots"])
                for o in req["options"]]
        else:
            lines.append(f"Courses: {', '.join(_courses_of(req))}")
        if req.get("own_courses") is True:
            lines.append("A course can count for only one of these "
                         "requirements.")
        text = "\n".join(lines)
        out.append(
            Chunk(
                id=f"{major.id}-requirement-{i:02d}",
                text=text,
                title=heading,
                source=req_source,
                type="requirement",
                degrees=tags,
                course_id=None,
            )
        )

    lines = ["UW general education requirements:"]
    for cat in categories:
        lines.append(f"- {cat['name']} ({cat['code']}): {cat['credits']} credits")
    lines.append(f"Total credits to graduate: {catalog['gen_ed']['total_credits']}")
    out.append(
        Chunk(
            id=prefix + "uw-gen-ed-requirements",
            text="\n".join(lines),
            title="UW general education requirements",
            source=req_source,
            type="gen_ed",
            degrees=tags,
            course_id=None,
        )
    )
    return out


# ------------------------------------------------------------------- sources


@dataclass(frozen=True)
class SourceDoc:
    doc_id: str
    title: str
    source: str
    retrieved: str
    degrees: tuple
    body: str


_KEYS = {"title", "source", "retrieved", "degrees"}


def _major_ids() -> tuple:
    """The ids of the degree files that come with the project."""
    return tuple(
        load_major(json.loads(f.read_text(encoding="utf-8"))).id
        for f in sorted(_DEGREE_FILES.glob("*.json")))


def load_source(path, majors=None) -> SourceDoc:
    p = Path(path)
    name = p.name

    def bad(msg):
        return SourceError(f"{name}: {msg}")

    doc_id = p.name[:-3] if p.name.endswith(".md") else p.stem
    if not CHUNK_ID_RE.match(doc_id):
        raise bad(f"invalid doc id {doc_id!r}")
    try:
        text = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise bad(f"cannot read file: {e}")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise bad("missing front matter")
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        raise bad("unclosed front matter")
    meta: dict[str, str] = {}
    for line in lines[1:end]:
        if not line.strip():
            continue
        if ":" not in line:
            raise bad(f"malformed front matter line: {line!r}")
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.strip()
        if key not in _KEYS:
            raise bad(f"unknown front matter key {key!r}")
        if key in meta:
            raise bad(f"duplicate front matter key {key!r}")
        meta[key] = value
    for key in sorted(_KEYS):
        if key not in meta:
            raise bad(f"missing front matter key {key!r}")
        if not meta[key]:
            raise bad(f"empty front matter value for {key!r}")
    if not meta["source"].startswith("https://"):
        raise bad("source must start with https://")
    if not _DATE_RE.match(meta["retrieved"]):
        raise bad(f"invalid retrieved date {meta['retrieved']!r}")
    try:
        datetime.date.fromisoformat(meta["retrieved"])
    except ValueError:
        raise bad(f"invalid retrieved date {meta['retrieved']!r}")
    degs = [d.strip() for d in meta["degrees"].split(",")]
    for d in degs:
        if d != "all" and d not in (_major_ids() if majors is None
                                    else majors):
            raise bad(f"invalid degree {d!r}")
    body = "\n".join(lines[end + 1 :]).strip()
    if not body:
        raise bad("empty body")
    return SourceDoc(
        doc_id=doc_id,
        title=meta["title"],
        source=meta["source"],
        retrieved=meta["retrieved"],
        degrees=tuple(sorted(set(degs))),
        body=body,
    )


def load_sources(dir, majors=None) -> list[SourceDoc]:
    d = Path(dir)
    if not d.is_dir():
        raise SourceError(f"sources directory not found: {d}")
    files = sorted(
        (f for f in d.iterdir() if f.is_file() and f.name.endswith(".md")),
        key=lambda f: f.name,
    )
    return [load_source(f, majors) for f in files]


# ------------------------------------------------------------------ chunking


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _sections(body: str):
    """Yield (heading or None, [paragraphs])."""
    sections = []
    heading = None
    lines: list[str] = []

    def close():
        paras, cur = [], []
        for ln in lines:
            if ln.strip():
                cur.append(ln)
            elif cur:
                paras.append("\n".join(cur).strip())
                cur = []
        if cur:
            paras.append("\n".join(cur).strip())
        if paras:
            sections.append((heading, paras))

    for line in body.split("\n"):
        if line.startswith("#"):
            close()
            heading = line.lstrip("#").strip()
            lines = []
        else:
            lines.append(line)
    close()
    return sections


def chunk_document(doc: SourceDoc, max_words: int = 300, overlap_words: int = 50) -> list[Chunk]:
    if not _is_int(max_words) or max_words < 50:
        raise ValueError("max_words must be an int >= 50")
    if not _is_int(overlap_words) or not 0 <= overlap_words < max_words:
        raise ValueError("overlap_words must be an int with 0 <= overlap_words < max_words")
    step = max_words - overlap_words

    chunks: list[Chunk] = []
    n = 0

    for heading, paras in _sections(doc.body):
        prefix = f"{doc.title} > {heading}" if heading else doc.title
        contents: list[str] = []
        cur: list[str] = []
        cur_words = 0

        def flush():
            nonlocal cur, cur_words
            if cur:
                contents.append("\n\n".join(cur))
            cur, cur_words = [], 0

        for para in paras:
            words = para.split()
            wc = len(words)
            if wc > max_words:
                flush()
                start = 0
                while True:
                    contents.append(" ".join(words[start : start + max_words]))
                    if start + max_words >= wc:
                        break
                    start += step
            elif cur_words + wc <= max_words:
                cur.append(para)
                cur_words += wc
            else:
                flush()
                cur, cur_words = [para], wc
        flush()

        for content in contents:
            n += 1
            chunks.append(
                Chunk(
                    id=f"{doc.doc_id}-{n:03d}",
                    text=f"{prefix}\n\n{content}",
                    title=prefix,
                    source=doc.source,
                    type="prose",
                    degrees=doc.degrees,
                    course_id=None,
                )
            )
    return chunks
