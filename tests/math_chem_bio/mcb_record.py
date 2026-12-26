"""Records the "before" answers of AC-22 (specs/math-chem-bio.md), with the code and data of
commit 4bb5066, the last one before this spec.

Run ONCE, as a test inside a frozen checkout of that commit, so that the checkout's own pytest
settings decide which code is imported:

    git worktree add --detach <scratch>/before 4bb5066
    cp tests/math_chem_bio/mcb_record.py <scratch>/before/tests/test_mcb_record_run.py
    cd <scratch>/before
    MCB_OUT=<project>/tests/math_chem_bio/mcb_recorded.json.gz \
        <project>/.venv/bin/python -m pytest tests/test_mcb_record_run.py -p no:cacheprovider -q -s
    cd <project> && git worktree remove --force <scratch>/before

It writes:
- "new": 200 requests each for Economics and Physics, the SHA-256 of every answer and every 10th
  answer in full (made like tests/own_courses/oc_record.py, fixed seed).
- "honors": for the CS and HCDE requests of tests/own_courses that have a completed honors course,
  the SHA-256 of the answer at 4bb5066. (Their older recording, from commit 1c5b0ff, differs for
  these requests since specs/econ-physics.md section 5b, so it can't serve as "before".)
"""
import gzip
import json
import os
import random
import sys
from pathlib import Path

SEED = 20261225
PER_MAJOR = 200
FULL_EVERY = 10
HONORS = {f"MATH {n}" for n in (134, 135, 136)} | {f"PHYS {n}" for n in (141, 142, 143)}


def completed_honors(request):
    """The honors courses a request lists as completed, however the id is written."""
    done = request.get("completed")
    if not isinstance(done, list):
        return set()
    return {" ".join(c.split()).upper() for c in done if isinstance(c, str)} & HONORS


def record(baseline, out_path):
    sys.path.append(str(baseline / "tests" / "own_courses"))
    import advisor.planner
    import oc_record
    from advisor.catalog_files import read_catalog
    from advisor.planner import parse_catalog

    imported = Path(advisor.planner.__file__).resolve()
    assert baseline in imported.parents, f"advisor was imported from {imported}, not {baseline}"

    out = {"commit": "4bb5066", "seed": SEED, "new": {}, "honors": {}}
    for number, major in enumerate(("econ", "physics")):
        data = read_catalog(baseline / "data" / "degrees" / f"{major}.json")
        catalog = parse_catalog(data)
        pool, early = oc_record.completed_pool(data)
        rng = random.Random(SEED + number)
        requests, hashes, full, seen, kinds = [], [], {}, set(), {}
        while len(requests) < PER_MAJOR:
            request = oc_record.make_request(rng, data, pool, early)
            key = json.dumps(request, sort_keys=True)
            if key in seen:
                continue
            seen.add(key)
            text = oc_record.answer(catalog, request)
            kind = json.loads(text).get("error", "plan")
            kinds[kind] = kinds.get(kind, 0) + 1
            if len(requests) % FULL_EVERY == 0:
                full[str(len(requests))] = text
            requests.append(request)
            hashes.append(oc_record.digest(text))
        out["new"][major] = {"requests": requests, "sha256": hashes, "full": full, "kinds": kinds}
        print(major, len(requests), kinds)

    old = json.loads(gzip.decompress(oc_record.OUT.read_bytes()))["majors"]
    for major in ("cs", "hcde"):
        catalog = parse_catalog(read_catalog(baseline / "data" / "degrees" / f"{major}.json"))
        out["honors"][major] = {
            str(i): oc_record.digest(oc_record.answer(catalog, request))
            for i, request in enumerate(old[major]["requests"]) if completed_honors(request)}
        print(major, "requests with a completed honors course:", len(out["honors"][major]))
    text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    out_path.write_bytes(gzip.compress(text.encode("utf-8"), 9, mtime=0))
    print("wrote", out_path, out_path.stat().st_size, "bytes")


def test_record():
    record(Path(__file__).resolve().parents[1], Path(os.environ["MCB_OUT"]))
