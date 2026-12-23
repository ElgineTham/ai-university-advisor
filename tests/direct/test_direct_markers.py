"""Sections 2 and 3: markers offered to Claude and replaced in its reply
(AC-3, AC-4, AC-7, AC-8, AC-10, AC-11, AC-13)."""
import json

import pytest

from advisor.knowledge.errors import LLMError

from agent_helpers import resp
from direct_helpers import (ASK_UNCLEAR, BAD, HEADER, NO_OPTION_PLAN, ONE, ONE_OPTION,
                            PLANS_TITLE, Q, SUMMER, TWO, check_filled, check_stream,
                            claude_for, content, marker, marker_line, mp, one_delta_each,
                            plans_of, rounds_for, stream_pieces, tables, timed_deltas)
from orch_helpers import (FakeStream, agent_answer, course, deltas, final, make, prompt, run,
                          search, statuses, write_message)

M1, M2 = marker(1), marker(2)


def body_of(msg):
    head, tail = f"{Q}\n\n<tool_results>\n", "\n</tool_results>"
    assert msg.startswith(head) and msg.endswith(tail), msg
    return msg[len(head):-len(tail)]


def today_body(rounds):
    """Today's {results} block for these tool rounds."""
    oracle = agent_answer("x [1].", gather=rounds, question=Q)
    parts = [s.text for s in oracle.sources]
    parts += ["Tool error: " + json.dumps(t.content, ensure_ascii=False)
              for t in oracle.tool_calls if not t.ok]
    return "\n\n".join(parts) if parts else "No results."


def assert_today(body, rounds):
    """Equal to today's results, the JSON of tool errors compared as values."""
    today = today_body(rounds)
    a, b = body.split("Tool error: "), today.split("Tool error: ")
    assert a[0] == b[0] and len(a) == len(b), body
    assert [json.loads(x) for x in a[1:]] == [json.loads(x) for x in b[1:]], body


def assert_offered(msg, rounds, lines):
    """The message is today's, plus the marker block at the end of <tool_results>."""
    block = "\n".join([PLANS_TITLE] + lines)
    body = body_of(msg)
    assert body.endswith("\n" + block), body
    # one or two newlines before the block: the spec doesn't say
    assert_today(body[:-len(block)].rstrip("\n"), rounds)


def lines_for(inp, n=1, first=1):
    return [marker_line(first + i, n, limit, summer)
            for i, (_, limit, summer) in enumerate(plans_of(inp))]


def offered_lines(msg):
    body = body_of(msg)
    assert PLANS_TITLE in body, body
    return body[body.index(PLANS_TITLE):].split("\n")[1:]


# ---------------------------------------------------------------- section 2

def test_contract_one_plan_offers_one_marker_with_the_full_results_kept():
    claude = claude_for(["Ok [1]."])
    run(claude, Q)
    assert_offered(write_message(claude), rounds_for(ONE),
                   ["{{PLAN_1}}: from [1], up to 18 credits per quarter, without summer quarters"])


def test_contract_summer_plan_says_with_summer_quarters():
    claude = claude_for(["Ok [1]."], rounds_for(SUMMER))
    run(claude, Q)
    assert_offered(write_message(claude), rounds_for(SUMMER),
                   ["{{PLAN_1}}: from [1], up to 15 credits per quarter, with summer quarters"])


def test_ac4_two_options_give_two_markers_with_their_limits_and_summer_wording():
    c = content(TWO)
    assert c["feasible"] is False and [o["plan"] is not None for o in c["options"]] == [True] * 2
    claude = claude_for(["Ok [1]."], rounds_for(TWO))
    run(claude, Q)
    (a, b) = c["options"]
    assert_offered(write_message(claude), rounds_for(TWO), [
        f"{M1}: from [1], up to {a['credit_limit']} credits per quarter, without summer quarters",
        f"{M2}: from [1], up to {b['credit_limit']} credits per quarter, with summer quarters"])


def test_contract_an_option_without_a_plan_gets_no_marker():
    assert [o["plan"] is None for o in content(ONE_OPTION)["options"]] == [True, False]
    claude = claude_for(["Ok [1]."], rounds_for(ONE_OPTION))
    run(claude, Q)
    lines = offered_lines(write_message(claude))
    assert lines == lines_for(ONE_OPTION) and len(lines) == 1 and "with summer" in lines[0]


def test_contract_markers_follow_source_order_and_real_source_numbers():
    rounds = [resp(search()), resp(mp(BAD, "bad")), resp(mp(TWO, "a")), resp(course()),
              resp(mp(ONE, "b"))]
    claude = claude_for([f"{M1}\n{M2}\n{marker(3)}"], rounds)
    a = final(run(claude, Q))
    # two search chunks are [1] [2], the first plan [3], the course [4], the second plan [5]
    assert [s.n for s in a.sources] == [1, 2, 3, 4, 5]
    assert offered_lines(write_message(claude)) == (
        lines_for(TWO, n=3) + lines_for(ONE, n=5, first=3))
    expected = tables(TWO, 3) + tables(ONE, 5)
    check_filled(a.answer, expected, ["", "", "", ""])
    assert [s.n for s in a.citations] == [3, 5]


@pytest.mark.parametrize("rounds", [
    [], [resp(course())], [resp(search())], [resp(mp(NO_OPTION_PLAN))], [resp(mp(BAD))],
    [resp(course()), resp(mp(ASK_UNCLEAR))],
], ids=["nothing", "course", "search", "no_option_plan", "failed_plan", "course_then_ask"])
def test_ac13_results_without_a_plan_leave_the_request_as_today(rounds):
    claude = claude_for(["Ok [1]."], rounds)
    run(claude, Q)
    (kw,) = claude.calls("write")
    assert set(kw) == {"model", "max_tokens", "system", "messages", "output_config"}
    assert kw["system"] == prompt("WRITE_PROMPT")
    (msg,) = kw["messages"]
    assert msg["role"] == "user" and PLANS_TITLE not in msg["content"]
    assert "{{" not in msg["content"]
    assert_today(body_of(msg["content"]), rounds)


# ---------------------------------------------------------------- AC-3, AC-4, AC-11

PIECES = ["Here is your plan [1].\n\n", "{{PLAN_1}}", "\n\nGood luck."]


def test_ac3_stream_puts_the_table_in_place_and_cites_its_source():
    claude = claude_for(list(PIECES))
    events = run(claude, Q)
    a, sent = check_stream(events)
    (table,) = tables(ONE)
    assert a.status == "answered" and a.refusal_reason is None
    check_filled(a.answer, [table], ["Here is your plan [1].", "Good luck."])
    one_delta_each(sent, [table])
    assert a.raw == "".join(PIECES)
    assert [s.n for s in a.citations] == [1]
    assert statuses(events) == ["lookup", "plan", "write"]
    assert claude.kinds() == ["route", "gather", "gather", "write"]


def test_ac3_ask_gives_the_same_answer_as_stream():
    a = make(claude_for(list(PIECES))).ask(Q)
    b = final(run(claude_for(list(PIECES)), Q))
    assert a == b and tables(ONE)[0] in a.answer and "{{" not in a.answer
    assert [s.n for s in a.citations] == [1]


def test_ac3_the_table_alone_counts_as_cited_text():
    a, _ = check_stream(run(claude_for(["Your plan:\n", M1]), Q))
    assert a.status == "answered" and [s.n for s in a.citations] == [1]
    check_filled(a.answer, tables(ONE), ["Your plan:", ""])


def test_ac4_each_marker_becomes_its_own_table():
    events, _, claude = stream_pieces(
        ["Two ways [1].\nFirst:\n", M1, "\nSecond:\n", M2, "\nPick one."], (TWO,))
    a, sent = check_stream(events)
    first, second = tables(TWO)
    assert first != second
    check_filled(a.answer, [first, second], ["Two ways [1].\nFirst:", "Second:", "Pick one."])
    one_delta_each(sent, [first, second])
    assert claude.kinds() == ["route", "write"]


def test_ac4_markers_used_out_of_order_keep_their_own_tables():
    events, _, _ = stream_pieces([M2 + "\n" + M1], (TWO,))
    a, _ = check_stream(events)
    first, second = tables(TWO)
    check_filled(a.answer, [second, first], ["", "", ""])


def test_ac4_only_sources_of_inserted_tables_are_cited():
    events, _, _ = stream_pieces([M2], (ONE, SUMMER))
    a, _ = check_stream(events)
    assert [s.n for s in a.citations] == [2]
    check_filled(a.answer, tables(SUMMER, 2), ["", ""])


@pytest.mark.parametrize("pieces", [[M1], list(M1), [" \n" + M1 + "\n\n"]],
                         ids=["whole", "chars", "padded"])
def test_ac11_a_reply_that_is_only_a_marker_is_answered(pieces):
    events, _, _ = stream_pieces(pieces)
    a, sent = check_stream(events)
    (table,) = tables(ONE)
    assert (a.status, a.refusal_reason, a.answer) == ("answered", None, table)
    assert [s.n for s in a.citations] == [1]
    assert len(sent) == 1 and sent[0].strip() == table
    assert a.raw == "".join(pieces)


def test_contract_a_reply_that_only_asks_about_a_plan_has_no_table():
    events, _, _ = stream_pieces(["CSE 332 is in Winter 2028 [1]."])
    a, _ = check_stream(events)
    assert a.answer == "CSE 332 is in Winter 2028 [1]."


def test_contract_nothing_is_sent_before_the_first_source_or_table():
    pieces = ["Here is your plan. ", "It is below.\n", "{{PLAN", "_1}}", " Done."]
    seen = timed_deltas(pieces)
    assert seen and seen[0][0] == 4, seen  # released by the completed marker
    assert seen[0][1].startswith("Here is your plan.") and HEADER in seen[0][1]


def test_contract_text_before_a_possible_marker_is_not_held_after_a_citation():
    seen = timed_deltas(["Fits [1]. Plan: ", "{{PL", "AN_1}}", " bye"])
    early = "".join(t for p, t in seen if p <= 2)
    assert early.rstrip() == "Fits [1]. Plan:", seen


def test_contract_text_that_turns_out_not_to_be_a_marker_is_released_at_once():
    seen = timed_deltas(["Fact [1]. {", "{not", " one", " end"])
    assert "".join(t for p, t in seen if p <= 2).rstrip() == "Fact [1]. {{not", seen


# ---------------------------------------------------------------- AC-10: splits

SHAPES = {
    "start": (M1 + "\nAfter [1].", ["", "After [1]."]),
    "end": ("Before [1].\n" + M1, ["Before [1].", ""]),
    "inside_a_line": ("See [1] " + M1 + " now.", ["See [1]", "now."]),
    "alone": (M1, ["", ""]),
    "uncited_prose": ("See " + M1 + " now.", ["See", "now."]),
    "two_in_a_row": ("A [1].\n" + M1 + M2 + "\nB.", ["A [1].", "", "B."]),
}


def check_shape(name, pieces):
    inp = TWO if name == "two_in_a_row" else ONE
    tabs = tables(inp)
    reply, prose = SHAPES[name]
    assert "".join(pieces) == reply
    events, _, _ = stream_pieces(pieces, (inp,))
    a, sent = check_stream(events)
    assert a.status == "answered", a
    check_filled(a.answer, tabs, prose)
    one_delta_each(sent, tabs)
    assert a.raw == reply
    assert [s.n for s in a.citations] == [1]
    return a.answer


@pytest.mark.parametrize("name", SHAPES)
def test_ac10_split_at_every_position(name):
    reply = SHAPES[name][0]
    whole = check_shape(name, [reply])
    for i in range(1, len(reply)):
        assert check_shape(name, [reply[:i], reply[i:]]) == whole, i


@pytest.mark.parametrize("name", SHAPES)
def test_ac10_one_character_per_delta(name):
    reply = SHAPES[name][0]
    assert check_shape(name, list(reply)) == check_shape(name, [reply])


def test_ac10_every_three_way_split_of_a_marker():
    reply = "A [1] " + M1 + " b"
    lo, hi = reply.index("{"), reply.index("}}") + 2
    (table,) = tables(ONE)
    for i in range(lo, hi + 1):
        for j in range(i + 1, hi + 1):
            events, _, _ = stream_pieces([reply[:i], reply[i:j], reply[j:]])
            a, sent = check_stream(events)
            check_filled(a.answer, [table], ["A [1]", "b"])
            one_delta_each(sent, [table])


def splits(reply):
    return [[reply], list(reply)] + [[reply[:i], reply[i:]] for i in range(1, len(reply))]


@pytest.mark.parametrize("ordinary", [
    "a { b", "a {{ b", "set {1, 2}", "{{x}} and {{ name }}", "{PLAN_1}", "{{{ x }}}",
    "{{P is short", "ends with {", "ends with {{", "{", "}}",
])
def test_ac10_ordinary_braces_arrive_unchanged(ordinary):
    reply = f"Fact [1]. {ordinary}"
    for pieces in splits(reply):
        events, _, _ = stream_pieces(pieces)
        a, sent = check_stream(events)
        assert a.answer == reply, pieces
        assert "".join(sent).strip() == reply, pieces


@pytest.mark.parametrize("reply", ["Fact [1]. {{" + M1, "Fact [1]. {" + M1 + "}"],
                         ids=["braces_before", "braces_around"])
def test_ac10_braces_next_to_a_marker_are_kept(reply):
    before, after = reply.split(M1)
    for pieces in splits(reply):
        events, _, _ = stream_pieces(pieces)
        a, _ = check_stream(events)
        check_filled(a.answer, tables(ONE), [before.strip(), after])


def test_ac10_a_marker_cut_off_at_the_end_is_never_sent():
    """Ambiguity: "A marker, or part of one, is never sent", read literally, also covers a
    reply cut off by max_tokens inside a marker."""
    events, _, _ = stream_pieces(["Fact [1].\n", "{{PLAN_"], stop_reason="max_tokens")
    a, sent = check_stream(events)
    assert "".join(sent).strip() == a.answer == "Fact [1]."


# ---------------------------------------------------------------- AC-7

@pytest.mark.parametrize("bad", ["{{PLAN_9}}", "{{PLAN_0}}", "{{PLAN_x}}", "{{PLAN_2}}"])
def test_ac7_unknown_markers_are_removed(bad):
    reply = f"Fact [1]. {bad} End."
    for pieces in splits(reply):
        events, _, _ = stream_pieces(pieces)
        a, sent = check_stream(events)
        assert a.status == "answered" and " ".join(a.answer.split()) == "Fact [1]. End.", pieces
        assert HEADER not in a.answer and "{" not in "".join(sent), pieces
        assert a.raw == reply


@pytest.mark.parametrize("reply", ["{{PLAN_1}}\n{{PLAN_1}}", "{{PLAN_1}}{{PLAN_1}}{{PLAN_1}}",
                                   "{{PLAN_9}}{{PLAN_1}}{{PLAN_1}}{{PLAN_x}}"])
def test_ac7_repeated_markers_are_removed(reply):
    for pieces in [[reply], list(reply)]:
        events, _, _ = stream_pieces(pieces)
        a, sent = check_stream(events)
        assert a.answer == tables(ONE)[0]
        assert "{" not in "".join(sent)
        one_delta_each(sent, tables(ONE))


@pytest.mark.parametrize("inps", [(NO_OPTION_PLAN,), ()], ids=["no_option_plan", "no_tools"])
def test_ac7_a_marker_with_no_plans_is_removed_and_releases_nothing(inps):
    events, _, _ = stream_pieces(["No plan. ", M1, " Sorry."], inps)
    a = final(events)
    assert deltas(events) == [] and a.citations == []
    assert (a.status, a.refusal_reason) == ("refused", "uncited")
    assert "{{" not in a.answer


# ---------------------------------------------------------------- special replies

@pytest.mark.parametrize("word", ["ASK", "CHAT", "REFUSE", "OFFTOPIC"])
@pytest.mark.parametrize("split", ["whole", "chars"])
def test_contract_special_replies_behave_as_today_and_lose_their_markers(word, split):
    reply = f"{word} Shall I {M1} show it?"
    events, _, _ = stream_pieces([reply] if split == "whole" else list(reply))
    a = final(events)
    today = agent_answer(f"{word} Shall I  show it?", gather=[resp(mp(ONE))], question=Q)
    assert deltas(events) == []
    assert (a.status, a.refusal_reason) == (today.status, today.refusal_reason)
    assert " ".join(a.answer.split()) == " ".join(today.answer.split())
    assert HEADER not in a.answer and "{{" not in a.answer
    assert a.citations == []
    assert a.raw == reply


# ---------------------------------------------------------------- AC-8

def consume(stream):
    claude = claude_for(stream)
    seen = []
    with pytest.raises(LLMError):
        for e in make(claude).stream(Q):
            seen.append(e)
    assert all(e["type"] != "done" for e in seen)
    assert claude.kinds() == ["route", "gather", "gather", "write"]
    return seen


@pytest.mark.parametrize("fail", ["enter", 0, 1, 2, "final"])
def test_ac8_a_failing_writing_call_raises_llm_error(fail):
    seen = consume(FakeStream([M1, " More."], fail=fail))
    assert "{{" not in "".join(deltas(seen))
    if fail in (1, 2):
        assert tables(ONE)[0] in "".join(deltas(seen))


@pytest.mark.parametrize("stop_reason", [None, "refusal"])
def test_ac8_an_incomplete_reply_raises_even_after_the_table(stop_reason):
    seen = consume(FakeStream([M1, " More."], stop_reason=stop_reason))
    assert tables(ONE)[0] in "".join(deltas(seen))


def test_ac8_a_reply_cut_off_by_max_tokens_keeps_the_table():
    events, _, _ = stream_pieces([M1, "\nAnd the"], stop_reason="max_tokens")
    a, _ = check_stream(events)
    check_filled(a.answer, tables(ONE), ["", "And the"])
