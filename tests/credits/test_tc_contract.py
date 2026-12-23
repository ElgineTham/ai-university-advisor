"""AC-6 of specs/total-credits.md: the make_plan schema. completed_credits and the description
sentences are replaced by specs/credit-logic-in-code.md (tests/credit_logic/test_cl_tool.py)."""
import re

TOTAL_TEXT = (
    "Every credit the student says they have earned so far, including the courses in "
    "completed. Copy the number they gave, now or earlier in the conversation; don't add or "
    "subtract anything. null if they never gave a total.")
def make_plan_schema(tb):
    return next(s for s in tb.schemas() if s["name"] == "make_plan")


def test_ac6_total_credits_earned_property(tb):
    prop = make_plan_schema(tb)["input_schema"]["properties"]["total_credits_earned"]
    assert set(prop) == {"type", "description"} and prop["type"] == ["integer", "null"]
    # specs/credit-logic-in-code.md: the old text "plus" two points (checked in credit_logic)
    text = " ".join(prop["description"].split())
    assert [s for s in re.split(r"(?<=\.)\s+", TOTAL_TEXT) if s not in text] == []


def test_ac6_required_list(tb):
    s = make_plan_schema(tb)["input_schema"]
    assert s["required"] == ["start", "graduate_by", "total_credits_earned"]
    assert s["additionalProperties"] is False
