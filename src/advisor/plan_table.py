"""The Markdown table for a plan, so that Claude never has to retype one."""

from __future__ import annotations

__all__ = ["plan_table"]

_TERMS = {"AU": "Autumn", "WI": "Winter", "SP": "Spring", "SU": "Summer"}
_REQUIREMENTS = {
    "C": "English Composition", "RSN": "Reasoning", "W": "Writing",
    "A&H": "Arts and Humanities", "SSc": "Social Sciences",
    "NSc": "Natural Sciences", "AoI": "Areas of Inquiry", "DIV": "Diversity"}


def _slots(code: str, count: int, names: dict) -> str:
    plural = "" if count == 1 else "s"
    if code == "ELECTIVE":
        return f"{count} free elective{plural}"
    name = f"{names[code]} ({code})" if code in names else code
    return f"{count} {name} course{plural}"


def plan_table(plan: dict, n: int, names: dict | None = None) -> str:
    """The table for a plan dict from make_plan, citing source n.

    `names` maps area codes to names that replace the usual ones.
    """
    names = {**_REQUIREMENTS, **(names or {})}
    lines = ["| Quarter | Courses | Credits |", "|---|---|---|"]
    for quarter in plan["quarters"]:
        codes = quarter["slots"]
        # dict.fromkeys keeps the order of first appearance.
        items = list(quarter["courses"]) + [
            _slots(code, codes.count(code), names) for code in dict.fromkeys(codes)]
        if not items:
            continue
        term = quarter["term"]
        lines.append(f"| {_TERMS[term[:2]]} {term[2:]} | {', '.join(items)} "
                     f"| {quarter['credits']} |")
    lines.append(f"| **Total** | | **{plan['total_credits']}** [{n}] |")
    return "\n".join(lines)
