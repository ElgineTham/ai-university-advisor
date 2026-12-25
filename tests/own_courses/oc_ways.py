"""specs/own-courses.md AC-26: every way of giving the completed courses to labeled requirements,
worked out without planner code.

A *way* gives each completed course to one labeled n_of or credits requirement that lists it, or to
none (labeled all_of requirements keep their courses anyway). Ways are compared first by how much the
labeled requirements lack, earlier requirements first, and then by the number of courses, after the
unnecessary courses of each way are dropped. For each way, what is left is filled
in today's order: the requirements in listed order; suggested courses first, then those that need
the fewest courses, then the listed order (specs/planner-engine.md, planner-major-rules.md), and
courses that overlap a completed or picked one last. A labeled requirement gets courses until it
can be met together with the labeled ones before it; when its own list has nothing left, a course
from an earlier labeled list is added. If it can't be met at all, it gets as close as it can. Where the spec doesn't say which earlier list, every choice
is followed and the longest result counts for the way, so the bound holds for any choice.

Dropping is done cautiously (only with at least two labeled requirements): courses added last first,
never one on an unlabeled list or a prerequisite of such a course, and only if the labeled
requirements lack no more without it, with completed courses left where the way puts them and no
overlap exception."""
from itertools import combinations, product

from oc_brute import Major, problems


def _value(m, req, cid):
    return 1 if req["type"] == "n_of" else m.courses[cid]["credits"]


def _need(req):
    return req["n"] if req["type"] == "n_of" else req["min"]


class Fill:
    def __init__(self, content, completed):
        self.m = m = Major(content)
        self.content = content
        self.completed = list(completed)
        self.done = m.mask(completed)
        self.labeled = [i for i, r in enumerate(m.reqs)
                        if r.get("own_courses") and r["type"] != "all_of"]
        self.reserved = 0
        for r in m.reqs:
            if r.get("own_courses") and r["type"] == "all_of":
                self.reserved |= m.mask(r["courses"])

    def ways(self):
        m = self.m
        courses = [c for c in self.completed
                   if not m.bit[c] & self.reserved
                   and any(c in m.reqs[i]["courses"] for i in self.labeled)]
        targets = [[None] + [i for i in self.labeled if c in m.reqs[i]["courses"]]
                   for c in courses]
        for choice in product(*targets):
            way = {c: i for c, i in zip(courses, choice) if i is not None}
            given = m.mask(way)
            # Two overlapping completed courses don't both count.
            if any(m.over[c] & (given | self.reserved & self.done) for c in way):
                continue
            yield way

    def fits(self, wanted, way, have, exempt):
        """Can the labeled requirements in `wanted`, pairs of (index, amount), be met together? Completed courses count only
        where `way` puts them; planned courses may be shared out freely. `exempt` holds (index,
        course) for a course picked for that requirement because nothing else was left."""
        m = self.m
        seen = set()

        def place(k, used, free_of_overlap):
            if k == len(wanted):
                return True
            key = (k, used, free_of_overlap)
            if key in seen:
                return False
            seen.add(key)
            index, amount = wanted[k]
            if not amount:
                return place(k + 1, used, free_of_overlap)
            req = m.reqs[index]
            free = [c for c in req["courses"]
                    if have & m.bit[c] and not used & m.bit[c]
                    and (not self.done & m.bit[c] or way.get(c) == index)]
            minimal = []
            for size in range(1, len(free) + 1):
                for chosen in combinations(free, size):
                    if sum(_value(m, req, c) for c in chosen) < amount:
                        continue
                    if any(s <= set(chosen) for s in minimal):
                        continue
                    minimal.append(set(chosen))
                    now, extra, ok = used, free_of_overlap, True
                    for c in chosen:
                        if (index, c) in exempt:
                            extra |= m.bit[c]
                        elif m.over[c] & now & ~extra:
                            ok = False
                            break
                        now |= m.bit[c]
                    if ok and place(k + 1, now, extra):
                        return True
            return False

        return place(0, self.reserved, 0)

    def amount(self, earlier, index, way, have, exempt):
        """The most of the requirement at `index` that fits next to `earlier`."""
        for amount in range(_need(self.m.reqs[index]), 0, -1):
            if self.fits(earlier + [(index, amount)], way, have, exempt):
                return amount
        return 0

    def lack(self, way, have, exempt):
        """How much each labeled requirement lacks, earlier requirements first."""
        got = []
        for i in self.labeled:
            got.append((i, self.amount(got, i, way, have, exempt)))
        return tuple(_need(self.m.reqs[i]) - a for i, a in got)

    def drop(self, way, have, exempt, order):
        """The courses of `order` that stay."""
        m = self.m
        if sum(bool(r.get("own_courses")) for r in m.reqs) < 2:
            return order
        keep = set()
        for r in m.reqs:
            if not r.get("own_courses") or r["type"] == "all_of":
                keep.update(r["courses"])
        todo = list(keep)
        while todo:
            for group in m.courses[todo.pop()]["prereqs"]:
                todo += [c for c in group if c not in keep]
                keep.update(group)
        lack = self.lack(way, have, exempt)
        stays = list(order)
        for cid in reversed(order):
            rest = have & ~m.bit[cid]
            if cid in keep or any(cid in group and not rest & m.mask(group)
                                  for other in stays if other != cid
                                  for group in m.courses[other]["prereqs"]):
                continue
            if self.lack(way, rest, frozenset()) <= lack:
                have = rest
                stays.remove(cid)
        return tuple(stays)

    # A state is (have, exempt, planned in the order added).

    def add(self, state, cid):
        m = self.m
        have, exempt, order = state
        if have & m.bit[cid]:
            return state
        for group in m.courses[cid]["prereqs"]:
            have = state[0]
            if not have & m.mask(group):
                clean = [c for c in group if not m.over[c] & have]
                state = self.add(state, (clean or group)[0])
        have, exempt, order = state
        return have | m.bit[cid], exempt, order + (cid,)

    def in_order(self, state, req):
        """The courses of `req` that can still be added, in today's order."""
        m = self.m
        have = state[0]
        suggested = req.get("suggested", [])

        def key(item):
            position, cid = item
            clash = bool(m.over[cid] & have)
            if cid in suggested:
                return (clash, 0, suggested.index(cid), 0)
            return (clash, 1, len(self.add(state, cid)[2]) - len(state[2]), position)

        left = [(p, c) for p, c in enumerate(req["courses"]) if not have & m.bit[c]]
        return [c for _, c in sorted(left, key=key)]

    def pick(self, state, cid, index):
        """Add `cid` for the requirement at `index`."""
        clash = self.m.over[cid] & state[0]
        have, exempt, order = self.add(state, cid)
        return have, (exempt | {(index, cid)}) if clash else exempt, order

    def counted(self, state, req, forced):
        """Today's count of an unlabeled requirement: overlapping courses count once, except those
        picked for it because nothing else was left (`forced`)."""
        m = self.m
        first = sorted((c for c in self.completed if c in req["courses"]),
                       key=lambda c: (-m.courses[c]["credits"], c))
        taken, total = 0, 0
        for c in first + [c for c in state[2] if c in req["courses"]]:
            if forced & m.bit[c] or not m.over[c] & taken:
                taken |= m.bit[c]
                total += _value(m, req, c)
        return total

    def longest(self, way):
        """(planned courses, lack) of this way. Where the spec leaves a choice of earlier list, the
        worst result."""
        m = self.m

        def go(index, state, got):
            if index == len(m.reqs):
                have, exempt, order = state
                stays = self.drop(way, have, exempt, order)
                have = self.done | m.mask(stays)
                return stays, self.lack(way, have, exempt)
            req = m.reqs[index]
            if req["type"] == "all_of":
                for cid in req["courses"]:
                    state = self.add(state, cid)
                return go(index + 1, state, got)
            if not req.get("own_courses"):
                forced = 0
                while self.counted(state, req, forced) < _need(req):
                    left = self.in_order(state, req)
                    if not left:
                        break
                    if m.over[left[0]] & state[0]:
                        forced |= m.bit[left[0]]
                    state = self.pick(state, left[0], index)
                return go(index + 1, state, got)
            met = got + [(index, _need(req))]
            if self.fits(met, way, state[0], state[1]):
                return go(index + 1, state, met)
            own = self.in_order(state, req)
            if own:
                return go(index, self.pick(state, own[0], index), got)
            earlier = [j for j, _ in got]
            everything = state
            for j in earlier:
                for cid in self.in_order(state, m.reqs[j]):
                    everything = self.pick(everything, cid, j)
            now = self.amount(got, index, way, state[0], state[1])
            best = self.amount(got, index, way, everything[0], everything[1])
            if best <= now:                                # as close as it can get
                return go(index + 1, state, got + [(index, now)])
            wanted = got + [(index, best)]
            choices = []
            for j in earlier:
                tried = [self.pick(state, c, j) for c in self.in_order(state, m.reqs[j])]
                helps = [s for s in tried if self.fits(wanted, way, s[0], s[1])]
                choices += (helps or tried)[:1]
            return max((go(index, s, got) for s in choices), key=lambda o: (o[1], len(o[0])))

        return go(0, (self.done, frozenset(), ()), [])


def fewest_possible(content, completed):
    """No right plan is shorter than this: the fewest courses that meet every labeled n_of and
    credits requirement, sharing out freely. 0 if even all courses don't meet them."""
    fill = Fill(content, completed)
    m = fill.m
    reqs = [m.reqs[i] for i in fill.labeled]
    rest = [c for c in m.ids if c not in completed]
    for size in range(len(rest) + 1):
        for extra in combinations(rest, size):
            if m.fits(reqs, m.mask(list(completed) + list(extra)), fill.done, fill.reserved):
                return size
    return 0


def lack_of(content, completed, planned):
    """How much each labeled n_of and credits requirement lacks in this plan, earlier ones first.
    Shares out freely and allows the overlap exception, so it never overstates the lack."""
    fill = Fill(content, completed)
    m = fill.m
    have = fill.done | m.mask(planned)
    got, out = [], []
    for i in fill.labeled:
        req = m.reqs[i]
        amount = m.most(got, req, have, fill.done, fill.reserved)
        if amount:
            got.append({**req, "n" if req["type"] == "n_of" else "min": amount})
        out.append(_need(req) - amount)
    return tuple(out)


def shorter_way(content, completed, planned):
    """A way that gives a better right plan than `planned`, as (way, courses, its lack, the plan's
    lack), or None. Better: the labeled requirements lack less, earlier ones first; or they lack the
    same and fewer courses are added."""
    mine = lack_of(content, completed, planned)
    if not any(mine) and len(planned) <= fewest_possible(content, completed):
        return None
    fill = Fill(content, completed)
    for way in fill.ways():
        courses, lack = fill.longest(way)
        if (lack, len(courses)) < (mine, len(planned)) and not problems(
                content, completed, list(courses)):
            return way, list(courses), lack, mine
    return None


def unnecessary(content, completed, planned):
    """The planned courses that section 3 says must be dropped. Lenient where it can't be told
    from outside why a course was added: a course on an unlabeled list is never named, nor is one
    on the list of a labeled requirement that can't be met, or on a list linked to that one by
    shared courses. A course is named only if the others
    meet everything with no two overlapping courses used, so no exception for a course "picked
    because nothing else was left" is assumed."""
    m = Major(content)
    done = m.mask(completed)
    have = done | m.mask(planned)
    reserved, keep, met, unmet = 0, set(), [], set()
    for req in m.reqs:
        if not req.get("own_courses"):
            keep.update(req["courses"])
        elif req["type"] == "all_of":
            reserved |= m.mask(req["courses"])
            keep.update(req["courses"])
    for req in m.reqs:
        if req.get("own_courses") and req["type"] != "all_of":
            if m.fits(met + [req], have, done, reserved):
                met.append(req)
            else:
                unmet.update(req["courses"])
    # A course can free another one for a requirement that can't be fully met: keep every list
    # that is linked to such a requirement by shared courses.
    lists = [set(r["courses"]) for r in m.reqs if r.get("own_courses")]
    while any(entries & unmet and not entries <= unmet for entries in lists):
        unmet.update(*(entries for entries in lists if entries & unmet))
    keep |= unmet
    # A prerequisite of a course on an unlabeled list may have been added for that requirement.
    shared = [c for r in m.reqs if not r.get("own_courses") for c in r["courses"]]
    while shared:
        for group in m.courses[shared.pop()]["prereqs"]:
            shared += [c for c in group if c not in keep]
            keep.update(group)
    out = []
    for cid in planned:
        if cid in keep:
            continue
        rest = have & ~m.bit[cid]
        prerequisite = any(cid in group and not rest & m.mask(group)
                           for other in planned if other != cid
                           for group in m.courses[other]["prereqs"])
        if not prerequisite and m.fits(met, rest, rest, reserved):
            out.append(cid)
    return out
