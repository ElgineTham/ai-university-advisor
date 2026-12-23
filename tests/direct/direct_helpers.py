"""Helpers for tests/direct (spec: specs/direct-from-code.md). No network, key or model.

`render` is an oracle written from section 1 of the spec; `parse` reads a table back.
The code under test is imported inside functions, so each test fails on its own.
"""
import copy
import functools
import importlib
import json
import re

from agent_helpers import resp, tool_use
from orch_helpers import (Claude, FakeAgent, FakeStream, adv_mod, deltas, done_gathering,
                          final, make, toolbox)

Q = "Can I finish by spring 2030?"
HEADER = "| Quarter | Courses | Credits |"
SEPARATOR = "|---|---|---|"
PLANS_TITLE = "Plan tables you can insert:"
QUARTERS = {"AU": "Autumn", "WI": "Winter", "SP": "Spring", "SU": "Summer"}
NAMES = {"C": "English Composition", "RSN": "Reasoning", "W": "Writing",
         "A&H": "Arts and Humanities", "SSc": "Social Sciences", "NSc": "Natural Sciences",
         "AoI": "Areas of Inquiry", "DIV": "Diversity"}


def plan_table(plan, n):
    return importlib.import_module("advisor.plan_table").plan_table(plan, n)


# ---------------------------------------------------------------- table oracle and parser

def slot_text(code, count):
    s = "" if count == 1 else "s"
    if code == "ELECTIVE":
        return f"{count} free elective{s}"
    name = f"{NAMES[code]} ({code})" if code in NAMES else code
    return f"{count} {name} course{s}"


def render(plan, n):
    lines = [HEADER, SEPARATOR]
    for q in plan["quarters"]:
        if not q["courses"] and not q["slots"]:
            continue
        counts = {}
        for code in q["slots"]:
            counts[code] = counts.get(code, 0) + 1
        items = list(q["courses"]) + [slot_text(c, k) for c, k in counts.items()]
        term = f"{QUARTERS[q['term'][:2]]} {q['term'][2:]}"
        lines.append(f"| {term} | {', '.join(items)} | {q['credits']} |")
    lines.append(f"| **Total** | | **{plan['total_credits']}** [{n}] |")
    return "\n".join(lines)


def parse(table):
    """(rows, total, n); rows are (term, courses, {slot code: count}, credits)."""
    lines = table.split("\n")
    assert lines[:2] == [HEADER, SEPARATOR], table
    m = re.fullmatch(r"\| \*\*Total\*\* \| \| \*\*(\d+)\*\* \[(\d+)\] \|", lines[-1])
    assert m, lines[-1]
    by_name = {v: k for k, v in QUARTERS.items()}
    codes = {f"{v} ({k})": k for k, v in NAMES.items()}
    rows = []
    for line in lines[2:-1]:
        r = re.fullmatch(r"\| (Autumn|Winter|Spring|Summer) (\d{4}) \| ([^|]+) \| (\d+) \|", line)
        assert r, line
        courses, slots = [], {}
        for item in r[3].split(", "):
            e = re.fullmatch(r"(\d+) free electives?", item)
            s = re.fullmatch(r"(\d+) (.+) courses?", item)
            if e:
                code, count = "ELECTIVE", int(e[1])
            elif s:
                code, count = codes.get(s[2], s[2]), int(s[1])
            else:
                assert not slots, f"a course after a slot: {line}"
                courses.append(item)
                continue
            assert code not in slots, f"slots not grouped: {line}"
            slots[code] = count
        rows.append((by_name[r[1]] + r[2], courses, slots, int(r[4])))
    return rows, int(m[1]), int(m[2])


# ---------------------------------------------------------------- plan requests

def plan_input(**over):
    inp = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18,
           "total_credits_earned": None}
    inp.update(over)
    return inp


ONE = plan_input(completed=["CSE 121"])                    # a plan that fits
SUMMER = plan_input(max_credits=15, include_summer=True)   # a plan that fits, with summers
TWO = plan_input(max_credits=10)                           # doesn't fit, two option plans
ONE_OPTION = plan_input(graduate_by="SP2029", max_credits=10,
                        completed=["CSE 121", "MATH 124"])  # options: one without a plan
NO_OPTION_PLAN = plan_input(graduate_by="SP2029", max_credits=15)
SIX = ["CSE 121", "CSE 122", "MATH 124", "MATH 125", "PHYS 121", "CHEM 142"]  # 28 credits
ASK_UNCLEAR = plan_input(completed=SIX, total_credits_earned=28,
                         area_credits=[{"area": "SSc", "credits": 10, "source": "extra"}])
QUESTION = ("You said you have 28 credits in total, but the courses you listed and your other "
            "credits add up to 38. Which is right?")
ASK_OTHER = plan_input(completed=SIX[:4], total_credits_earned=10)
BAD = plan_input(start="nonsense")


def mp(inp=ONE, id="p1"):
    return tool_use(id, "make_plan", copy.deepcopy(inp))


@functools.lru_cache(maxsize=None)
def _content(key):
    res = toolbox().run("make_plan", json.loads(key))
    assert res.ok, res.content
    return res.content


def content(inp):
    return copy.deepcopy(_content(json.dumps(inp, sort_keys=True)))


def plans_of(inp):
    """[(plan, credit limit, summer)] for one successful make_plan call, in marker order."""
    c = content(inp)
    out = []
    if c.get("plan"):
        out.append((c["plan"], inp.get("max_credits", 15), inp.get("include_summer", False)))
    out += [(o["plan"], o["credit_limit"], o["include_summer"])
            for o in c.get("options", []) if o["plan"]]
    return out


def tables(inp, n=1):
    return [render(p, n) for p, _, _ in plans_of(inp)]


def marker(k):
    return "{{PLAN_%s}}" % k


def marker_line(k, n, limit, summer):
    word = "with" if summer else "without"
    return (f"{marker(k)}: from [{n}], up to {limit} credits per quarter, "
            f"{word} summer quarters")


# ---------------------------------------------------------------- runs

def rounds_for(*inps):
    """One make_plan call per round."""
    return [resp(mp(i, f"p{k}")) for k, i in enumerate(inps)]


def claude_for(written, rounds=None):
    rounds = [resp(mp(ONE))] if rounds is None else rounds
    return Claude(gather=list(rounds) + [done_gathering()], write=written)


@functools.lru_cache(maxsize=None)
def _findings(key):
    """What the real advisor gathers for these make_plan calls, computed once."""
    claude = Claude(gather=rounds_for(*json.loads(key)) + [done_gathering()])
    agent = adv_mod().AdvisorAgent(toolbox(), client=claude)
    return list(agent.gather([{"role": "user", "content": Q}]))[-1]


class Replay(FakeAgent):
    def __init__(self, *inps):
        super().__init__("advisor")
        self.findings = _findings(json.dumps(inps, sort_keys=True))

    def gather(self, messages):
        yield "plan"
        yield self.findings


def stream_pieces(pieces, inps=(ONE,), stop_reason="end_turn"):
    """Run a written reply over replayed findings. Returns (events, stream, claude)."""
    stream = FakeStream(pieces, stop_reason=stop_reason)
    claude = Claude(write=stream)
    events = list(make(claude, agents=[Replay(*inps)]).stream(Q))
    return events, stream, claude


def timed_deltas(pieces, inps=(ONE,)):
    """[(pieces Claude had written, delta text)]."""
    claude = Claude(write=pieces)
    return [(claude.write.pulled, e["text"])
            for e in make(claude, agents=[Replay(*inps)]).stream(Q) if e["type"] == "delta"]


def check_stream(events):
    """The invariants of every streamed reply. Returns (answer object, deltas)."""
    a = final(events)
    sent = deltas(events)
    assert all(isinstance(d, str) and d for d in sent)
    acc = ""
    for d in sent:
        acc += d
        assert a.answer.startswith(acc.strip()), ("sent text that isn't in the answer", sent)
        assert "{{PLAN" not in acc, sent
    assert "{{PLAN" not in a.answer, a.answer
    if sent:
        assert a.status == "answered"
        assert "".join(sent).strip() == a.answer.strip(), sent
    else:
        assert a.status != "answered", "an answered reply sent no delta"
    return a, sent


def check_filled(answer, tabs, prose):
    """answer is prose[0], tabs[0], prose[1], ... with a blank line around each table.

    Prose is compared without its outer whitespace (the spec doesn't say whether newlines
    Claude already wrote around a marker are kept or merged with the added blank lines).
    """
    assert len(prose) == len(tabs) + 1
    rest = answer
    for i, table in enumerate(tabs):
        assert table in rest, (table, rest)
        before, rest = rest.split(table, 1)
        assert before.strip() == prose[i], (before, prose[i])
        if i or prose[0]:
            # between two tables, the blank line is what was left after the previous one
            assert before.endswith("\n\n"), ("no blank line before the table", answer)
        if rest.strip():
            assert rest.startswith("\n\n"), ("no blank line after the table", answer)
    assert rest.strip() == prose[-1], (rest, prose[-1])


def one_delta_each(sent, tabs):
    for t in tabs:
        assert [d for d in sent if t in d], ("the table didn't arrive in one delta", sent)
    assert sum(d.count(HEADER) for d in sent) == len(tabs), sent
