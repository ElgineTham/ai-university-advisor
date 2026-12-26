"""Records the CS and HCDE plan requests of AC-11 (specs/own-courses.md).

Run ONCE against a frozen copy of the code from before the change (commit 1c5b0ff), with PYTHONPATH
pointing at that copy and the copy's root as the only argument:

    PYTHONPATH=<frozen copy>/<package root> .venv/bin/python tests/own_courses/oc_record.py <frozen copy>

It writes oc_recorded.json.gz next to this file: every request, the SHA-256 of every answer, and
every 25th answer in full so that a difference can be read. The requests come from a fixed seed, so
a second run of the same code writes the same file. test_oc_unchanged.py imports answer() from here,
so recording and comparing serialize an answer the same way.
"""
import copy
import gzip
import hashlib
import json
import random
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent / "oc_recorded.json.gz"
SEED = 20261224
PER_MAJOR = 2100
FULL_EVERY = 25
TERMS = ["WI", "SP", "SU", "AU"]


def answer(catalog, request):
    """The planner's whole answer to one request, as one string."""
    from advisor.planner import AdvisorError, make_plan

    try:
        out = {"plan": make_plan(catalog, **copy.deepcopy(request)).to_dict()}
    except AdvisorError as e:
        out = {"error": type(e).__name__, "message": str(e)}
        if hasattr(e, "unscheduled"):
            out["unscheduled"] = list(e.unscheduled)
            out["unscheduled_slots"] = list(e.unscheduled_slots)
    return json.dumps(out, ensure_ascii=False, separators=(",", ":"))


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def quarter(index):
    return f"{TERMS[index % 4]}{index // 4}"


def completed_pool(data):
    """(courses of the degree's and admission paths' requirements with their prerequisites,
    the same list's courses without prerequisites)."""
    degree = data["degree"]
    reqs = list(degree["requirements"])
    for path in degree.get("admission", {}).get("paths", []):
        reqs += path.get("requirements", [])
    # specs/math-chem-bio.md: a `sequence` requirement names its courses in its options' slots
    stack = [c for r in reqs
             for c in r.get("courses", [x for o in r.get("options", []) for s in o["slots"]
                                        for x in s])]
    seen = set()
    while stack:
        cid = stack.pop()
        if cid not in seen:
            seen.add(cid)
            stack.extend(p for group in data["courses"][cid]["prereqs"] for p in group)
    pool = sorted(seen)
    return pool, [c for c in pool if not data["courses"][c]["prereqs"]]


def make_request(rng, data, pool, early):
    degree = data["degree"]
    codes = [c["code"] for c in data["gen_ed"]["categories"]]
    paths = [p["id"] for p in degree.get("admission", {}).get("paths", [])]
    request = {}

    include_summer = rng.random() < 0.3
    start = 2026 * 4 + 3 + rng.choice([0, 0, 0, 0, 1, 2, 3, 4, 4, 5, 7, 8])
    if not include_summer and start % 4 == 2:
        start += 1
    span = rng.choice([1, 3, 6, 9, 11] + [15] * 5 + [19] * 5 + [23] * 4)
    end = start + span
    if not include_summer:
        if end % 4 == 2:
            end += 1
        # at most 24 quarters without summers
        while sum(i % 4 != 2 for i in range(start, end + 1)) > 24:
            end -= 1
            if end % 4 == 2:
                end -= 1
    else:
        end = min(end, start + 23)
    request["start"], request["graduate_by"] = quarter(start), quarter(end)
    if include_summer or rng.random() < 0.3:
        request["include_summer"] = include_summer
    if rng.random() < 0.8:
        request["max_credits"] = rng.choice([8, 10, 12, 14, 15, 16, 17, 18, 18, 19, 19, 20, 20, 20])

    shape = rng.random()
    if shape < 0.75:
        done = rng.sample(early, rng.randint(0, min(8, len(early))))
        done += rng.sample(pool, rng.choice([0, 1, 2, 4, 8, 14, 25]))
    elif shape < 0.85:
        done = rng.sample(pool, rng.randint(len(pool) // 3, len(pool)))
    else:
        done = []
    if done and rng.random() < 0.1:
        done.append(rng.choice(["ENGL 131", " math   124 ", "cse 142", done[0]]))
    if done or rng.random() < 0.5:
        request["completed"] = done

    if rng.random() < 0.35:
        credits = {code: rng.choice([0, 3, 5, 10, 15, 20])
                   for code in rng.sample(codes, rng.randint(0, 3))}
        if rng.random() < 0.5:
            credits["TOTAL"] = sum(credits.values()) + rng.choice([0, 5, 15, 45, 90, 150])
        request["completed_credits"] = credits

    points = degree.get("starting_points", [])
    if points and rng.random() < 0.5:
        request["starting_points"] = {
            p["id"]: rng.choice(p["options"])["course"] for p in points}
    elif rng.random() < 0.05:
        request["starting_points"] = {}

    if paths and rng.random() < 0.85:
        request["admission"] = rng.choice(paths)

    if rng.random() < 0.08:  # make it invalid in one way
        bad = [
            {"start": "FA2026"}, {"graduate_by": "AU26"},
            {"start": "AU2030", "graduate_by": "AU2027"},
            {"start": "SU2027", "include_summer": False},
            {"start": "AU2026", "graduate_by": "AU2036", "include_summer": False},
            {"max_credits": 0}, {"max_credits": 21}, {"max_credits": True},
            {"include_summer": "yes"}, {"completed": "CSE 142"}, {"completed": [142]},
            {"completed_credits": {"ART": 5}}, {"completed_credits": {"TOTAL": -1}},
            {"completed_credits": {codes[0]: 5, "TOTAL": 4}},
            {"starting_points": {"nope": "CSE 121"}}, {"starting_points": []},
            {"admission": "nope"},
        ]
        if points:
            bad.append({"starting_points": {points[0]["id"]: "CSE 999"}})
        request.update(copy.deepcopy(rng.choice(bad)))
    return request


def main(baseline):
    import advisor.planner
    from advisor.catalog_files import read_catalog
    from advisor.planner import parse_catalog

    baseline = Path(baseline).resolve()
    imported = Path(advisor.planner.__file__).resolve()
    if baseline not in imported.parents:
        sys.exit(f"refusing to record: advisor was imported from {imported}, not from {baseline}")

    out = {"seed": SEED, "majors": {}}
    for number, major in enumerate(("cs", "hcde")):
        data = read_catalog(baseline / "data" / "degrees" / f"{major}.json")
        catalog = parse_catalog(data)
        pool, early = completed_pool(data)
        rng = random.Random(SEED + number)
        requests, hashes, full, seen = [], [], {}, set()
        while len(requests) < PER_MAJOR:
            request = make_request(rng, data, pool, early)
            key = json.dumps(request, sort_keys=True)
            if key in seen:
                continue
            seen.add(key)
            text = answer(catalog, request)
            if len(requests) % FULL_EVERY == 0:
                full[str(len(requests))] = text
            requests.append(request)
            hashes.append(digest(text))
        out["majors"][major] = {"requests": requests, "sha256": hashes, "full": full,
                                "kinds": kinds(catalog, requests)}
        print(major, len(requests), out["majors"][major]["kinds"])
    text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    OUT.write_bytes(gzip.compress(text.encode("utf-8"), 9, mtime=0))
    print("wrote", OUT, OUT.stat().st_size, "bytes")


def kinds(catalog, requests):
    """How many answers were plans and how many of each error."""
    count = {}
    for request in requests:
        out = json.loads(answer(catalog, request))
        name = out.get("error", "plan")
        count[name] = count.get(name, 0) + 1
    return count


if __name__ == "__main__":
    main(sys.argv[1])
