"""AC-3 and AC-4 of specs/area-credits.md: the existing behaviour rule 5 relies on."""
import pytest

from credits_helpers import FOUR, earned, planner_calls, reference, reject, request, run

# FOUR (18 credits) + PHYS 121 (5) + CHEM 142 (5) = 28 credits
SIX = FOUR + ["PHYS 121", "CHEM 142"]
NSC = {"NSc": 10}


def test_ac3_total_28_with_the_area_is_invalid_and_names_28_and_38(tb):
    message, seen = planner_calls(
        lambda: reject(tb, request(28, completed=SIX, areas=NSC)))
    assert "28" in message and "38" in message, message
    assert seen == [], "the planner was called"


def test_ac3_the_same_call_without_the_area_works(tb):
    c = run(tb, request(28, completed=SIX))
    assert c["feasible"] is True
    assert c["facts"]["earned_credits"]["total"] == 28
    assert c["facts"]["earned_credits"]["from_listed_courses"] == 28
    assert c["facts"]["earned_credits"]["other"] == 0
    assert c["plan"] == reference({"TOTAL": 0}, SIX)


def test_ac4_total_38_with_the_area_works(tb):
    c = run(tb, request(38, completed=SIX, areas=NSC))
    assert c["feasible"] is True
    used = c["facts"]["earned_credits"]
    assert (used["total"], used["from_listed_courses"], used["other"]) == (38, 28, 10)
    assert c["plan"] == reference({"NSc": 10, "TOTAL": 10}, SIX)


def test_ac4_total_37_with_the_area_is_invalid(tb):
    message = reject(tb, request(37, completed=SIX, areas=NSC))
    assert "37" in message and "38" in message, message
