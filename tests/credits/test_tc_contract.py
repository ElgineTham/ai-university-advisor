"""AC-6 of specs/total-credits.md: the make_plan schema and description."""
TOTAL_TEXT = (
    "Every credit the student says they have earned so far, including the courses in "
    "completed. Copy the number they gave, now or earlier in the conversation; don't add or "
    "subtract anything. null if they never gave a total.")
CREDITS_TEXT = (
    "Credits per gen-ed category (C, RSN, W, A&H, SSc, NSc, AoI, DIV), when the student said "
    "which categories their credits are in. If the student gave a number of credits on top of "
    "the courses in completed instead of an overall total, pass null in total_credits_earned "
    "and that number as TOTAL here; TOTAL includes any category credits. No other keys are "
    "allowed.")
# The sentences of the description from before this change that don't depend on wording of
# the new rules; all of them must stay.
OLD_SENTENCES = [
    "Build a quarter-by-quarter course plan for the UW CS B.S.",
    "It needs a start quarter and a graduation quarter in the AU2026 format (AU, WI, SP or SU "
    "followed by a four-digit year).",
    "Optionally pass completed courses, a per-quarter credit cap, whether summer quarters may "
    "be used, and credits already earned per gen-ed category.",
    "Don't include credits from courses already listed in completed: the planner counts those "
    "automatically.",
    "Returns the plan, or feasible=false with the courses that could not be scheduled.",
    "The result also has facts: the lowest credit limit that works with and without summer, "
    "the last quarter with named courses, the last quarter of the plan, the heaviest "
    "quarter's credits and the summers used.",
    "Optionally pass starting_points, an object mapping an id to the course the student "
    "starts in:",
]


def make_plan_schema(tb):
    return next(s for s in tb.schemas() if s["name"] == "make_plan")


def test_ac6_total_credits_earned_property(tb):
    props = make_plan_schema(tb)["input_schema"]["properties"]
    assert props["total_credits_earned"] == {"type": ["integer", "null"],
                                             "description": TOTAL_TEXT}


def test_ac6_required_list(tb):
    s = make_plan_schema(tb)["input_schema"]
    assert s["required"] == ["start", "graduate_by", "total_credits_earned"]
    assert s["additionalProperties"] is False


def test_ac6_completed_credits_description(tb):
    cc = make_plan_schema(tb)["input_schema"]["properties"]["completed_credits"]
    assert cc == {"type": ["object", "null"], "additionalProperties": {"type": "integer"},
                  "description": CREDITS_TEXT}


def test_ac6_tool_description_keeps_its_sentences(tb):
    d = " ".join(make_plan_schema(tb)["description"].split())
    assert [s for s in OLD_SENTENCES if s not in d] == []
