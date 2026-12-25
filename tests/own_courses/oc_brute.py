"""The independent check of AC-10: is a plan right, by section 3 of specs/own-courses.md? It tries
every way of sharing out the courses. It works on the catalog dict and imports no planner code.

Reading of the spec used here (lenient where the spec leaves room):
- Labeled all_of requirements take their courses first. The other labeled requirements are then
  taken in listed order. Each must fit together with those before it; if it doesn't, every course
  on its list that would let it get more must already be completed or planned ("nothing left to
  add on any of these lists that helps"), and it keeps as much as it can get for the requirements
  after it ("earlier requirements first"). No courses from earlier lists may get it closer.
  It also must not be possible to meet it with those before it by adding any courses, such as one
  from an earlier list ("Adding courses"), with no two overlapping courses used.
- Two overlapping courses don't both go to labeled requirements, unless one of them is a planned
  course for a requirement in which every course still left out overlaps a completed or planned
  one ("picked because nothing else was left").
"""
from itertools import combinations


class Major:
    def __init__(self, content):
        self.courses = content["courses"]
        self.reqs = content["degree"]["requirements"]
        self.ids = sorted(self.courses)
        self.bit = {cid: 1 << i for i, cid in enumerate(self.ids)}
        self.over = {cid: 0 for cid in self.ids}
        for cid, course in self.courses.items():
            for other in course.get("overlaps", []):
                self.over[cid] |= self.bit[other]
                self.over[other] |= self.bit[cid]

    def mask(self, ids):
        out = 0
        for cid in ids:
            out |= self.bit[cid]
        return out

    def members(self, mask):
        return [cid for cid in self.ids if mask & self.bit[cid]]

    def meets(self, req, chosen):
        if req["type"] == "n_of":
            return len(chosen) >= req["n"]
        return sum(self.courses[c]["credits"] for c in chosen) >= req["min"]

    def most(self, earlier, req, have, completed, reserved):
        """The most of `req` (courses or credits) that can be met next to `earlier`."""
        key = "n" if req["type"] == "n_of" else "min"
        for amount in range(req[key], 0, -1):
            if self.fits(earlier + [{**req, key: amount}], have, completed, reserved):
                return amount
        return 0

    def nothing_else_left(self, req, have):
        return all(have & self.bit[c] or self.over[c] & have for c in req["courses"])

    def fits(self, reqs, have, completed, reserved=0):
        """Can every requirement in `reqs` get what it needs from `have`, with no course used
        twice? `reserved` are the courses of the labeled all_of requirements."""
        forced = [self.nothing_else_left(r, have) for r in reqs]
        seen = set()

        def place(i, used, exempt):
            if i == len(reqs):
                return True
            key = (i, used, exempt)
            if key in seen:
                return False
            seen.add(key)
            free = [c for c in reqs[i]["courses"]
                    if have & self.bit[c] and not used & self.bit[c]]
            minimal = []
            for size in range(1, len(free) + 1):
                for chosen in combinations(free, size):
                    if not self.meets(reqs[i], chosen):
                        continue
                    if any(m <= set(chosen) for m in minimal):
                        continue
                    minimal.append(set(chosen))
                    now, now_exempt, ok = used, exempt, True
                    for c in chosen:
                        excused = forced[i] and not completed & self.bit[c]
                        if not excused and self.over[c] & now & ~now_exempt:
                            ok = False
                            break
                        now |= self.bit[c]
                        if excused:
                            now_exempt |= self.bit[c]
                    if ok and place(i + 1, now, now_exempt):
                        return True
            return False

        return place(0, reserved, 0)


def problems(content, completed, planned):
    """Why this plan is not right; [] if it is."""
    m = Major(content)
    done, new = m.mask(completed), m.mask(planned)
    have = done | new
    out = []
    if done & new or len(planned) != len(set(planned)):
        out.append("a completed course or the same course is planned again")
    for cid in planned:
        for group in m.courses[cid]["prereqs"]:
            if not have & m.mask(group):
                out.append(f"{cid} is planned without its prerequisite {group}")

    labeled, reserved = [], 0
    for index, req in enumerate(m.reqs):
        wanted = m.mask(req["courses"])
        if req["type"] == "all_of":
            if wanted & have != wanted:
                out.append(f"requirement {index} (all_of) misses {m.members(wanted & ~have)}")
            if req.get("own_courses"):
                reserved |= wanted
        elif req.get("own_courses"):
            labeled.append((index, req))
        elif wanted & have != wanted:
            # A requirement that shares: today's rule, on its own.
            if not m.fits([req], have, done):
                out.append(f"requirement {index} (shared) is not met, though courses are left")

    everything = m.mask(m.ids)
    enforced = []
    for index, req in labeled:
        if m.fits(enforced + [req], have, done, reserved):
            pass
        elif (m.fits(enforced + [req], have | m.mask(req["courses"]), done, reserved)
              or (m.most(enforced, req, have | m.mask(req["courses"]),
                         have | m.mask(req["courses"]), reserved)
                  > m.most(enforced, req, have, have, reserved))):
            out.append(f"requirement {index} (labeled) can't be met next to the labeled ones "
                       f"before it, though courses are left")
        elif m.fits(enforced + [req], everything, everything, reserved):
            out.append(f"requirement {index} (labeled) isn't met, though adding courses from "
                       f"earlier lists would meet it with those before it")
        elif (m.most(enforced, req, everything, everything, reserved)
              > m.most(enforced, req, have, done, reserved)):
            out.append(f"requirement {index} (labeled) isn't as close as it can get: courses from "
                       f"earlier lists would bring it closer")
        amount = m.most(enforced, req, have, done, reserved)
        if amount:
            enforced.append({**req, "n" if req["type"] == "n_of" else "min": amount})
    return out


def all_labeled_fit(content, courses):
    """Can all requirements (all of them labeled n_of) be met from `courses`?"""
    m = Major(content)
    return m.fits(m.reqs, m.mask(courses), 0)


def fewest_to_add(content, completed):
    """For a major of labeled n_of requirements: the smallest number of further courses with which
    all of them are met, or None if even all courses are not enough."""
    rest = [c for c in sorted(content["courses"]) if c not in completed]
    for size in range(len(rest) + 1):
        for extra in combinations(rest, size):
            if all_labeled_fit(content, list(completed) + list(extra)):
                return size
    return None


# ------------------------------------------- the number of added courses, with overlapping courses
# Only for majors of labeled n_of requirements without prerequisites. "Strict" means that no two
# overlapping courses are both used: the exception for a course picked because nothing else was
# left is not applied.

def strict_fit(m, reqs, have):
    mask = m.mask(have)
    return m.fits(reqs, mask, mask)


def strict_fewest_to_add(content, completed):
    """The fewest further courses with which all requirements are met strictly, or None."""
    m = Major(content)
    rest = [c for c in m.ids if c not in completed]
    for size in range(len(rest) + 1):
        for extra in combinations(rest, size):
            if strict_fit(m, m.reqs, list(completed) + list(extra)):
                return size
    return None
