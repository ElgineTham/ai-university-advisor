"""Agentic advisor: Claude calls the advisor tools and answers with citations.

Patch point for the Anthropic client: ``advisor.agent.anthropic`` (the module
imported here); ``Agent`` calls ``anthropic.Anthropic()`` when no client is given.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass

import anthropic

from advisor.knowledge.answer import REFUSAL_MESSAGE
from advisor.knowledge.errors import LLMError, LLMNotConfigured
from advisor.knowledge.llm import DEFAULT_MODEL

__all__ = ["Agent", "AgentAnswer", "Source", "ToolCall", "AGENT_SYSTEM_PROMPT",
           "OFF_TOPIC_MESSAGE"]

OFF_TOPIC_MESSAGE = ("I can only help with UW CS advising. Try asking about "
                     "courses, degree plans or applying to the major.")

AGENT_SYSTEM_PROMPT = """You are an academic advising assistant for University of Washington Allen School CS B.S. students.

Rules:
- Use the tools rather than your own memory for course facts, degree plans and policies. Call a tool whenever the question involves any of these.
- Answer ONLY from tool results. After each claim, add a citation using the [n] source numbers shown in the tool results, like [1] or [2].
- Never make up courses, rules, numbers or deadlines. If the tool results do not contain a detail, do not state it.
- Only if the question needs personal records or adviser actions (transcripts, GPA, add codes, petitions, holds), reply starting with the word REFUSE, optionally followed by a short reason, and nothing else.
- If the question is unrelated to UW CS advising, reply with the single word OFFTOPIC and nothing else. Judge follow-ups by the earlier messages. Greetings, thanks and questions about what you can do are not off topic (see CHAT below).
- If you need information you cannot look up, such as the student's start and graduation quarters for a plan, reply starting with the word ASK followed by one short question.
- In tool calls, use short codes: quarters in the AU2026 format (AU, WI, SP or SU followed by the year) and the requirement codes.
- In every reply to the student, write quarters in full, such as "Autumn 2026", never AU2026. Keep course codes such as CSE 403.
- In replies, write requirement names in full, with the code in round brackets the first time in that reply: English Composition (C), Reasoning (RSN), Writing (W), Arts and Humanities (A&H), Social Sciences (SSc), Natural Sciences (NSc), Areas of Inquiry (AoI), Diversity (DIV). Write "free elective" for ELECTIVE, and say "course", not "slot". Call the make_plan tool "the planner", and never mention internal field names such as facts or feasible. Do not use the word "feasible" in replies at all; say the plan "fits" or "doesn't fit" instead.
- When the student says how much programming they have done or where they placed, pass starting_points to make_plan.
- Do not reply with ASK only because the student has not said that. Leave starting_points out so the default is used, and if the result says assumed: true, state which starting course you assumed and that the student can start later if they placed higher.
- Call recommended courses recommended, never required.
- When make_plan returns feasible: false, read facts.lowest_credit_limit and, before answering, call make_plan again (same round if both apply, other arguments unchanged) for each option that is not null, is allowed by the 18-credit rule below and that the student hasn't ruled out: without summer, at max_credits = without_summer; with summer (include_summer: true), at the original credit limit if with_summer is at or below it, otherwise at max_credits = with_summer (heavier quarters and summers together).
- Never exceed or override a credit limit or summer preference the student stated.
- Don't build a plan above 18 credits unless the student agreed to it. If an option needs 19 or 20, say how many credits it needs instead.
- Offer every option that worked, with its credit limit. Say something is the only way, the lowest limit, or impossible only if facts shows it.
- Take statements about when named courses end, when the plan ends, the heaviest quarter and the summers used from facts, not from your own reading of the plan. The slots after last_course_quarter are still required for the degree, so don't say the requirements are finished then.
- When the student already has credits or completed courses, the plan's total counts only what is left to take. Say so, and never suggest that a plan that fits leaves the student short of 180 credits because of it.
- When the student has said how many credits they have in total, now or earlier in the conversation, pass that exact number as total_credits_earned in every make_plan call; otherwise pass null. Never work out the number yourself, and don't confuse it with a per-quarter credit limit.
- If make_plan says that the total is lower than the listed courses, don't guess: tell the student both numbers and ask which is right. Don't call it again with other numbers. The only exception is the rejection caused by area credits that the student didn't say were extra, described below.
- When facts.earned_credits.other is above 0, say how many earned credits the plan counts (facts.earned_credits.total).
- When facts.earned_credits.not_used_yet is above 0, say that this many of the student's credits aren't used yet, because you don't know which requirements they cover, and ask whether any were in a gen-ed area, so that the plan can be shortened.
- When the student then names an area, pass it in completed_credits, together with the same total.
- Don't ask about areas, or mention unused credits, when facts.earned_credits.not_used_yet is 0 or null.
- completed_credits holds only credits that are not from the courses in completed.
- Area credits are extra when the student says so ("another 10 credits in natural sciences", additional, more, on top of, besides), when none of the listed courses could be in that area, or when they are answering your question about unused credits. Pass them in completed_credits.
- Area credits are already included when the student says they are from the listed courses, or says they are part "of the credits" ("10 of the credits are natural sciences") and a listed course could be in that area. Don't pass them.
- Area credits are unclear when it could be either ("I have 10 credits in natural sciences") and either the total leaves room for them on top of the listed courses or there is no total. Then don't call make_plan; reply starting with the word ASK followed by one short question: are those credits from the listed courses, or extra?
- When it could be either but the total has no room for the area credits on top of the listed courses, they are already included: don't pass them, and don't ask. If make_plan rejects the total because of the area credits, and the student didn't say they were extra, call it again once without those area credits and with the same total, and don't mention the rejected call in the reply.
- When you treated area credits as already included, say so in one short sentence, so that the student can correct it.
- Be concise.
- Use the earlier messages to understand follow-up questions. Carry over what the student already said (quarters, starting course, limits, completed courses) unless they change it.
- Earlier tool results and citation numbers are not available any more. For every fact or plan in your new reply, call the tools again and cite the new source numbers.
- For greetings, thanks and questions about what you can do, do not use REFUSE or OFFTOPIC. Reply starting with the word CHAT, then one or two sentences. Never put course, plan or policy facts in a CHAT reply."""


@dataclass(frozen=True)
class Source:
    n: int
    kind: str
    id: str
    title: str
    source: str | None
    text: str


@dataclass(frozen=True)
class ToolCall:
    name: str
    input: dict
    ok: bool
    content: dict


@dataclass(frozen=True)
class AgentAnswer:
    question: str
    answer: str
    status: str
    refusal_reason: str | None
    citations: list
    sources: list
    tool_calls: list
    raw: str | None


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


_MAX_HISTORY = 20
_MAX_CONTENT = {"user": 1000, "assistant": 12000}
_MAX_CHAT = 400


def _check_history(history) -> list[dict]:
    """Return a stripped copy of history, or raise ValueError(message)."""
    if history is None:
        return []
    if not isinstance(history, list):
        raise ValueError("history must be an array")
    if len(history) > _MAX_HISTORY:
        raise ValueError(f"history must have at most {_MAX_HISTORY} messages")
    if len(history) % 2:
        raise ValueError("history must end with an assistant message")
    clean = []
    for i, m in enumerate(history):
        if not isinstance(m, dict) or set(m) != {"role", "content"}:
            raise ValueError(
                "each history message must have exactly role and content")
        role = "assistant" if i % 2 else "user"
        if m["role"] != role:
            raise ValueError("history roles must alternate, starting with user")
        content = m["content"]
        if not isinstance(content, str) or not content.strip():
            raise ValueError("history content must be a non-blank string")
        content = content.strip()
        if len(content) > _MAX_CONTENT[role]:
            raise ValueError(f"history {role} content must be at most "
                             f"{_MAX_CONTENT[role]} characters")
        clean.append({"role": role, "content": content})
    return clean


def _without_citations(text: str) -> str:
    # Source numbers restart at 1 for each question.
    return re.sub(r"\s*\[\d+\]", "", text).strip() or "(no text)"


def _prepare(question, history) -> tuple[str, list[dict]]:
    """Return (question, messages to send), or raise ValueError(message)."""
    if not isinstance(question, str):
        raise ValueError("question must be a str")
    q = question.strip()
    if not q or len(q) > 1000:
        raise ValueError("question must be 1-1000 characters")
    messages = _check_history(history)
    for m in messages:
        if m["role"] == "assistant":
            m["content"] = _without_citations(m["content"])
    messages.append({"role": "user", "content": q})
    return q, messages


def _execute(toolbox, block, sources, tool_calls) -> tuple[str, bool]:
    """Run one tool call. Records it and its sources; returns (content, is_error)."""
    name, inp = block.name, block.input
    res = toolbox.run(name, inp)
    tool_calls.append(ToolCall(name, inp, res.ok, res.content))
    if not res.ok:
        return json.dumps(res.content), True
    if name == "search_knowledge":
        items = res.content.get("results", [])
        if not items:
            return "No results.", False
        parts = []
        for it in items:
            n = len(sources) + 1
            text = f"[{n}] {it['title']} ({it['source']})\n{it['text']}"
            sources.append(Source(n, "chunk", it["id"], it["title"],
                                  it["source"], text))
            parts.append(text)
        return "\n\n".join(parts), False
    if name in ("get_course", "get_unlocks", "make_plan"):
        s = Agent._tool_source(len(sources) + 1, name, inp, res.content)
        sources.append(s)
        return s.text, False
    return json.dumps(res.content), False


class Agent:
    def __init__(self, toolbox, client=None, model=None, max_tokens=2048,
                 max_steps=5):
        for name, v in (("max_tokens", max_tokens), ("max_steps", max_steps)):
            if not _is_int(v) or v < 1:
                raise ValueError(f"{name} must be an int >= 1")
        if client is None:
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise LLMNotConfigured("ANTHROPIC_API_KEY is not set")
            client = anthropic.Anthropic()
        self._toolbox = toolbox
        self._client = client
        self._model = (model or os.environ.get("ADVISOR_LLM_MODEL")
                       or DEFAULT_MODEL)
        self._max_tokens = max_tokens
        self._max_steps = max_steps

    @property
    def model(self) -> str:
        return self._model

    # ------------------------------------------------------------------
    def _call(self, messages):
        try:
            return self._client.messages.create(
                model=self._model,
                max_tokens=self._max_tokens,
                system=AGENT_SYSTEM_PROMPT,
                tools=self._toolbox.schemas(),
                messages=messages,
            )
        except Exception as e:
            raise LLMError(f"LLM call failed: {e}") from e

    @staticmethod
    def _tool_source(n, name, inp, content):
        if name == "get_course":
            cid = content["id"]
            title, sid, src = f"Course catalog: {cid}", f"get_course:{cid}", content.get("source")
        elif name == "get_unlocks":
            cid = content["id"]
            title = f"Course catalog: courses unlocked by {cid}"
            sid, src = f"get_unlocks:{cid}", None
        else:
            a, b = inp.get("start"), inp.get("graduate_by")
            title = f"Degree planner: {a} to {b}"
            sid, src = f"make_plan:{a}-{b}", None
        text = (f"[{n}] {title} ({src or 'advisor tool'})\n"
                + json.dumps(content, ensure_ascii=False))
        return Source(n, "tool", sid, title, src, text)

    def ask(self, question: str,
            history: list[dict] | None = None) -> AgentAnswer:
        q, messages = _prepare(question, history)
        sources: list[Source] = []
        tool_calls: list[ToolCall] = []
        rounds = 0
        while True:
            resp = self._call(messages)
            blocks, uses, texts = [], [], []
            for b in resp.content:
                t = getattr(b, "type", None)
                if t == "text":
                    texts.append(b.text)
                    blocks.append({"type": "text", "text": b.text})
                elif t == "tool_use":
                    uses.append(b)
                    blocks.append({"type": "tool_use", "id": b.id,
                                   "name": b.name, "input": b.input})
            if not uses:
                return self._finish(q, "".join(texts), sources, tool_calls)
            if rounds == self._max_steps:
                return AgentAnswer(q, REFUSAL_MESSAGE, "refused", "step_limit",
                                   [], sources, tool_calls, None)
            results = []
            for b in uses:
                content, is_err = _execute(self._toolbox, b, sources,
                                           tool_calls)
                results.append({"type": "tool_result", "tool_use_id": b.id,
                                "content": content, "is_error": is_err})
            messages.append({"role": "assistant", "content": blocks})
            messages.append({"role": "user", "content": results})
            rounds += 1

    @staticmethod
    def _finish(q, raw, sources, tool_calls) -> AgentAnswer:
        def refused(reason):
            return AgentAnswer(q, REFUSAL_MESSAGE, "refused", reason, [],
                               sources, tool_calls, raw)

        t = raw.strip()
        if re.match(r"REFUSE\b", t):
            return refused("llm")
        if re.match(r"OFFTOPIC\b", t):
            return AgentAnswer(q, OFF_TOPIC_MESSAGE, "refused", "off_topic",
                               [], sources, tool_calls, raw)
        if re.match(r"ASK\b", t):
            rest = t[3:].lstrip(": \t\r\n\f\v").strip()
            if not rest:
                return refused("uncited")
            return AgentAnswer(q, rest, "clarify", None, [], sources,
                               tool_calls, raw)
        if re.match(r"CHAT\b", t):
            rest = t[4:].lstrip(": \t\r\n\f\v").strip()
            if not rest or len(rest) > _MAX_CHAT:
                return refused("uncited")
            return AgentAnswer(q, rest, "chat", None, [], sources,
                               tool_calls, raw)
        order = []
        for m in re.finditer(r"\[(\d+)\]", t):
            if len(m.group(1)) > 9:
                continue
            n = int(m.group(1))
            if 1 <= n <= len(sources) and n not in order:
                order.append(n)
        if not order:
            return refused("uncited")
        return AgentAnswer(q, t, "answered", None,
                           [sources[n - 1] for n in order], sources,
                           tool_calls, raw)
