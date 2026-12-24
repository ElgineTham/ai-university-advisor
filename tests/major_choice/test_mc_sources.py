"""Section 4: the HCDE source pages hold no phone number and no personal email address
("shared addresses may stay")."""
import re

import pytest

from advisor.knowledge.chunks import load_source

from mc_helpers import SOURCES

# Shared office addresses. Add one here only after checking that it belongs to no one person.
SHARED = {"askhcde@uw.edu",
          # named after the department, not a person
          "humancentereddesignengineering@cloud.washington.edu"}

PHONE = re.compile(
    r"(?<![\w/.=-])(?:\+?1[\s.-]?)?"
    r"(?:\(\d{3}\)\s?|\d{3}[\s.\u2011\u2013-])?"   # area code, optional
    r"\d{3}[.\u2011\u2013-]\d{4}(?![\w/-])"
    r"|(?<![\w/.=-])(?:\(\d{3}\)\s?|\d{3}\s)\d{3}\s\d{4}(?!\w)"
    r"|tel:\+?\d+")
EMAIL = re.compile(r"[\w.+-]+(?:@|\s*[\[(]\s*at\s*[\])]\s*)[\w-]+(?:\.[\w-]+)+", re.I)

PAGES = sorted(p for p in SOURCES.glob("*.md") if "hcde" in load_source(p).degrees)


def phones(text):
    return PHONE.findall(text)


def personal_emails(text):
    return [e for e in EMAIL.findall(text) if e.lower() not in SHARED]


def test_the_patterns_find_what_they_should():
    for bad in ("206-543-1798", "(206) 543-1798", "206.543.1798", "+1 206 543 1798",
                "call 543-1798.", "tel:+12065431798"):
        assert phones(f"Phone: {bad}"), bad
    for fine in ("2024-2025", "HCDE 310, 2024", "MATH 124/125", "180 credits", "Box 352315",
                 "Seattle, WA 98195-2315"):
        assert not phones(fine), fine
    assert personal_emails("Ask jdoe@uw.edu or jane.doe [at] uw.edu") == [
        "jdoe@uw.edu", "jane.doe [at] uw.edu"]
    assert personal_emails("Ask askhcde@uw.edu or AskHCDE@uw.edu.") == []


def test_there_are_hcde_pages_to_check():
    assert len(PAGES) == 9


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_no_phone_number(page):
    assert phones(page.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_no_personal_email_address(page):
    assert personal_emails(page.read_text(encoding="utf-8")) == []
