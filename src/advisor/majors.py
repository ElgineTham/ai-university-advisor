"""The majors the advisor works for. Each degree file describes one."""

from __future__ import annotations

from dataclasses import dataclass, field

from advisor.planner import CatalogError

__all__ = ["Major", "load_major"]


@dataclass(frozen=True)
class Major:
    id: str
    short: str
    title: str
    audience: str
    adviser: str
    advising_label: str
    advising_url: str
    examples: tuple
    draft: bool = False
    has_starting_points: bool = True
    # Code to name, for the gen-ed areas that don't mean what they usually do.
    area_names: dict[str, str] = field(default_factory=dict)


# What a degree file without these fields means.
_CS = Major(
    id="cs",
    short="CS",
    title="Computer Science",
    audience="Allen School CS B.S.",
    adviser="an Allen School academic adviser",
    advising_label="Contact Allen School advising",
    advising_url=("https://www.cs.washington.edu/academics/undergraduate/"
                  "advising/"),
    examples=(
        "I'm new to programming. Make me a plan from autumn 2026 to spring "
        "2030.",
        "What do I need to take before CSE 332?",
        "How do I apply to the CS major?",
    ),
)


def _field(data: dict, key: str, default, kind: type, name: str):
    if key not in data:
        return default
    value = data[key]
    if not isinstance(value, kind):
        raise CatalogError(f"degree field {name!r} must be a {kind.__name__}")
    return value


def _area_names(catalog: dict) -> dict:
    """The names of the categories with `accepts`."""
    gen_ed = catalog.get("gen_ed")
    categories = gen_ed.get("categories") if isinstance(gen_ed, dict) else None
    if not isinstance(categories, list):
        return {}
    # The planner reports malformed categories; they are only skipped here.
    return {c["code"]: c["name"] for c in categories
            if isinstance(c, dict) and c.get("accepts")
            and isinstance(c.get("code"), str)
            and isinstance(c.get("name"), str)}


def load_major(catalog: dict) -> Major:
    """The major of a catalog dict, as `read_catalog` returns it."""
    degree = catalog.get("degree") if isinstance(catalog, dict) else None
    if not isinstance(degree, dict):
        raise CatalogError("'degree' must be an object")
    texts = {key: _field(degree, key, getattr(_CS, key), str, key)
             for key in ("id", "short", "title", "audience", "adviser")}
    advising = _field(degree, "advising", {}, dict, "advising")
    examples = _field(degree, "examples", list(_CS.examples), list,
                      "examples")
    if not all(isinstance(x, str) for x in examples):
        raise CatalogError("degree field 'examples' must be a list of str")
    return Major(
        **texts,
        advising_label=_field(advising, "label", _CS.advising_label, str,
                              "advising.label"),
        advising_url=_field(advising, "url", _CS.advising_url, str,
                            "advising.url"),
        examples=tuple(examples),
        draft=_field(degree, "draft", False, bool, "draft"),
        has_starting_points=bool(degree.get("starting_points")),
        area_names=_area_names(catalog),
    )
