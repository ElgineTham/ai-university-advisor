"""AC-15 of specs/total-credits.md: a sweep over totals and areas."""
import pytest

from credits_helpers import FOUR, electives, reference, request, run

DONE = {"none": ([], 0), "four": (FOUR, 18), "science": (FOUR + ["PHYS 121", "CHEM 142"], 28)}
AREAS = [{}, {"SSc": 15}, {"SSc": 3, "A&H": 3}, {"NSc": 20}, {"SSc": 100},
         {"C": 5, "RSN": 5, "W": 10, "A&H": 20, "SSc": 20, "NSc": 20, "AoI": 15, "DIV": 5}]


def totals(low):
    """Every credit for the first stretch, then coarser steps up to 400."""
    near = range(low, low + 8)
    every = {*near, *range(low + 8, 80, 5), *range(80, 201, 20), 399, 400}
    return sorted(t for t in every if low <= t <= 400)


@pytest.mark.parametrize("areas", AREAS, ids=repr)
@pytest.mark.parametrize("name", DONE)
def test_ac15_sweep(tb, name, areas):
    done, listed = DONE[name]
    categorised = sum(areas.values())
    previous = None
    for total in totals(listed + categorised):
        c = run(tb, request(total, completed=done, areas=areas or None))
        assert c["feasible"] is True, total
        plan, e = c["plan"], c["facts"]["earned_credits"]
        other = total - listed
        assert plan == reference(dict(areas, TOTAL=other), done), total
        unused = 0 if electives(plan) else max(
            0, min(other - categorised, total + plan["total_credits"] - 180))
        assert e == {"total": total, "from_listed_courses": listed, "other": other,
                     "not_used_yet": unused}, total
        assert e["from_listed_courses"] + e["other"] + plan["total_credits"] >= 180, total
        if previous is not None:
            assert plan["total_credits"] <= previous, total
        previous = plan["total_credits"]
