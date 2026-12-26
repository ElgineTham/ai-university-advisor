"""specs/math-chem-bio.md: the one CS card whose text changes (section 4, CS: its mathematics
requirement becomes a sequence; section 2: what the card of a sequence says)."""

CS_MATH_CARD = "cs-requirement-01"
SENTENCE = ("Complete one whole sequence. Courses from different sequences can't be "
            "combined.")
OPTIONS = [["MATH 124", "MATH 125", "MATH 126", "MATH 208"],
           ["MATH 134", "MATH 135", "MATH 136"]]


def assert_cs_math_card(text):
    missing = [c for option in OPTIONS for c in option if c not in text]
    assert not missing, (missing, text)
    assert SENTENCE in text, text
