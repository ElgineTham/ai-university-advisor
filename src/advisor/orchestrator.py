"""Orchestrator: routes each message, then writes the agent's findings up.

One call routes (answering greetings and the like itself), the chosen agent
gathers, and a final call with no tools writes the reply, which is streamed.

Patch point for the Anthropic client: ``advisor.orchestrator.anthropic``.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import replace
from typing import Iterator

import anthropic

from advisor.advisor_agent import ADVISOR_PROMPT
from advisor.agent import (
    Agent,
    AgentAnswer,
    _agent_prompt,
    _prepare,
)
from advisor.knowledge.answer import _refusal_message
from advisor.knowledge.errors import LLMError, LLMNotConfigured
from advisor.majors import _CS
from advisor.plan_table import plan_table

__all__ = ["Orchestrator", "ROUTE_PROMPT", "ADVISOR_PROMPT", "WRITE_PROMPT",
           "MINIMAL_THINKING"]

_DEFAULT_MODEL = "claude-sonnet-5-6"

MINIMAL_THINKING = (
    "Use absolutely minimal thinking, however long or hard the request is. Go "
    "on instinct and reply immediately. Even one line of thinking is a "
    "noticeable delay. The one exception is arithmetic that takes several "
    "steps: always work that out in your thinking, using only numbers. Your "
    "reply should still be complete.")

def _route_prompt(major) -> str:
    short = major.short
    return (
        "You are the front desk of an advising assistant for University of "
        f"Washington {short} {major.degree_type} students. For each student message do "
        "exactly one of these: (1) Greetings, thanks and questions about what "
        "you can do: reply starting with the word CHAT, then one or two "
        "sentences. You can help with course facts, prerequisites, degree "
        "plans, requirements and applying to the major. Never state a course, "
        "plan, credit or policy fact yourself. (2) Needs personal records or "
        "adviser actions (transcripts, GPA, add codes, petitions, holds): "
        f"reply starting with REFUSE. (3) Unrelated to UW {short} advising, "
        "and not about another UW major: reply with the single word OFFTOPIC. "
        "Judge follow-ups by the earlier messages. (4) Asks for a degree plan, "
        "the requirements or the admission rules of a different major: reply "
        "with the single word OTHERMAJOR. Comparing majors, applying to "
        f"{short}, and courses of any department are not this. (5) Asks for a "
        "plan but the start or graduation quarter is unknown: reply starting "
        "with ASK, then one short question. (6) Everything else, however "
        "simple it looks: call hand_off and write no text."
    ) + "\n\n" + MINIMAL_THINKING


def _write_prompt(major) -> str:
    return _agent_prompt(major) + "\n\n" + (
        "The tools have already been run for you. Their results, with source "
        "numbers, are in the last message. You cannot call tools now. Write "
        "the final reply to the student from those results. If something is "
        "missing, say what you could not find.") + "\n\n" + (
        "When the student asks for a plan, changes one, or you offer an option "
        "that has a plan, put its marker, such as {{PLAN_1}}, alone on its own "
        "line where the table belongs. It is replaced with the finished table. "
        "If they only ask something about a plan, answer without the marker. "
        "Never write a plan out quarter by quarter yourself, even if earlier "
        "replies in the conversation contain a table."
    ) + "\n\n" + MINIMAL_THINKING


ROUTE_PROMPT = _route_prompt(_CS)
WRITE_PROMPT = _write_prompt(_CS)


def _other_major_message(short: str, others: list[str]) -> str:
    if not others:
        return f"I can only help with {short} so far."
    listed = others[-1]
    if len(others) > 1:
        listed = f"{', '.join(others[:-1])} or {listed}"
    return (f"This chat is about {short}. I can also help with {listed}: "
            "choose it at the top of the page.")


# A reply that starts with one of these words is not a written answer.
_KEYWORD = re.compile(r"(?:CHAT|REFUSE|OFFTOPIC|ASK)\b")
# A citation that may still be arriving.
_UNFINISHED = re.compile(r"\[\d*\Z")
# The place for a plan table, such as {{PLAN_1}}.
_MARKER = re.compile(r"\{\{PLAN_\w*\}\}")
# What may be the start of a marker, at the end of the text so far.
_PARTIAL_MARKER = re.compile(
    r"\{(?:\{(?:P(?:L(?:A(?:N(?:_\w*\}?)?)?)?)?)?)?\Z")


def _has_citation(text: str, n_sources: int) -> bool:
    # The same numbers Agent._finish accepts.
    return any(len(m.group(1)) <= 9 and 1 <= int(m.group(1)) <= n_sources
               for m in re.finditer(r"\[(\d+)\]", text))


def _text_of(message) -> str:
    return "".join(b.text for b in message.content
                   if getattr(b, "type", None) == "text")


def _replace_markers(text: str, tables: dict, done: bool = False) -> str:
    """Put the tables where their markers are; drop repeated or unknown ones.

    While the text is still arriving (done is false), an end that may be the
    start of a marker is left out. So the result for a longer text always
    starts with the result for a shorter one, and can be streamed.
    """
    partial = _PARTIAL_MARKER.search(text)
    # A finished reply keeps a last "{" or "{{", but not a cut-off marker.
    if partial and (not done or partial.group().startswith("{{PLAN_")):
        text = text[:partial.start()]
    unused = dict(tables)

    def table(match):
        found = unused.pop(match.group(), None)
        return f"\n\n{found}\n\n" if found else ""

    return _MARKER.sub(table, text)


def _plans(findings, names: dict) -> tuple[dict, list[str]]:
    """Return ({marker: table}, one line describing each marker)."""
    # Each successful make_plan call has one source, in the same order.
    sources = [s for s in findings.sources if s.id.startswith("make_plan:")]
    results = [c.content for c in findings.tool_calls
               if c.ok and c.name == "make_plan"]
    tables, lines = {}, []
    for source, result in zip(sources, results):
        found = []
        if result.get("plan"):
            found.append((result["plan"], result["facts"]))
        found += [(o["plan"], o) for o in result.get("options", [])
                  if o["plan"]]
        for plan, limits in found:
            marker = f"{{{{PLAN_{len(tables) + 1}}}}}"
            summer = "with" if limits["include_summer"] else "without"
            tables[marker] = plan_table(plan, source.n, names)
            lines.append(
                f"{marker}: from [{source.n}], up to {limits['credit_limit']} "
                f"credits per quarter, {summer} summer quarters")
    return tables, lines


class Orchestrator:
    def __init__(self, agents, client=None, model=None, max_tokens=8192,
                 major=None, other_majors: list[str] = []):
        if not isinstance(agents, list) or not agents:
            raise ValueError("agents must be a non-empty list")
        if len({a.name for a in agents}) != len(agents):
            raise ValueError("agent names must be unique")
        if client is None:
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise LLMNotConfigured("ANTHROPIC_API_KEY is not set")
            client = anthropic.Anthropic()
        self._agents = list(agents)
        self._client = client
        self._model = (model or os.environ.get("ADVISOR_ORCHESTRATOR_MODEL")
                       or _DEFAULT_MODEL)
        self._max_tokens = max_tokens
        self._major = _CS if major is None else major
        self._other_majors = list(other_majors)

    @property
    def model(self) -> str:
        return self._model

    def ask(self, question: str,
            history: list[dict] | None = None) -> AgentAnswer:
        answer = None
        for event in self.stream(question, history):
            if event["type"] == "done":
                answer = event["answer"]
        return answer

    def stream(self, question: str,
               history: list[dict] | None = None) -> Iterator[dict]:
        # Not a generator itself, so bad input raises here and now.
        q, messages = _prepare(question, history)
        return self._events(q, messages)

    def _events(self, q, messages):
        agent, direct = self._route(q, messages)
        if direct is not None:
            yield {"type": "done", "answer": direct}
            return

        stage = "lookup"
        yield {"type": "status", "stage": stage}
        findings = None
        for item in agent.gather([dict(m) for m in messages]):
            if not isinstance(item, str):
                findings = item
            elif item != stage:
                stage = item
                yield {"type": "status", "stage": stage}
        if findings.step_limit:
            yield {"type": "done", "answer": AgentAnswer(
                q, _refusal_message(self._major), "refused", "step_limit", [],
                findings.sources, findings.tool_calls, None)}
            return
        if findings.ask_student is not None:
            yield {"type": "done", "answer": AgentAnswer(
                q, findings.ask_student, "clarify", None, [],
                findings.sources, findings.tool_calls, None)}
            return

        if stage != "write":
            yield {"type": "status", "stage": "write"}
        yield from self._write(q, messages[:-1], findings)

    def _hand_off_tool(self) -> dict:
        listed = "\n".join(f"- {a.name}: {a.description}" for a in self._agents)
        return {
            "name": "hand_off",
            "description": ("Hand the student's message to the agent that "
                            "handles it. Agents:\n" + listed),
            "input_schema": {
                "type": "object",
                "properties": {"agent": {
                    "type": "string",
                    "enum": [a.name for a in self._agents]}},
                "required": ["agent"],
                "additionalProperties": False,
            },
        }

    def _route(self, q, messages):
        """Return (agent, None) to hand off, or (None, answer) to reply now."""
        try:
            resp = self._client.messages.create(
                model=self._model,
                max_tokens=self._max_tokens,
                system=_route_prompt(self._major),
                tools=[self._hand_off_tool()],
                messages=list(messages),
                output_config={"effort": "low"},
            )
        except Exception as e:
            raise LLMError(f"LLM call failed: {e}") from e
        for b in resp.content:
            if (getattr(b, "type", None) == "tool_use"
                    and b.name == "hand_off"):
                wanted = b.input.get("agent")
                return next((a for a in self._agents if a.name == wanted),
                            self._agents[0]), None
        text = _text_of(resp)
        if re.match(r"OTHERMAJOR\b", text.strip()):
            message = _other_major_message(self._major.short,
                                           self._other_majors)
            return None, AgentAnswer(q, message, "refused", "other_major",
                                     [], [], [], text)
        if _KEYWORD.match(text.strip()):
            return None, Agent._finish(q, text, [], [], self._major)
        return self._agents[0], None

    def _write(self, q, history, findings):
        """Stream the reply: delta events, then done."""
        results = [s.text for s in findings.sources]
        results += [f"Tool error: {json.dumps(c.content)}"
                    for c in findings.tool_calls if not c.ok]
        joined = "\n\n".join(results) or "No results."
        tables, lines = _plans(findings, self._major.area_names)
        if lines:
            joined += "\n\nPlan tables you can insert:\n" + "\n".join(lines)
        messages = history + [{
            "role": "user",
            "content": f"{q}\n\n<tool_results>\n{joined}\n</tool_results>"}]
        text, sent, started = "", 0, False
        try:
            # No tools key: with tools, the text is held back until the end.
            with self._client.messages.stream(
                model=self._model,
                max_tokens=self._max_tokens,
                system=_write_prompt(self._major),
                messages=messages,
                output_config={"effort": "low"},
            ) as stream:
                for event in stream:
                    if (event.type != "content_block_delta"
                            or event.delta.type != "text_delta"):
                        continue
                    text += event.delta.text
                    shown = _replace_markers(text, tables)
                    # Hold everything until the reply is known to be cited.
                    if not started:
                        if (_KEYWORD.match(shown.lstrip()) or
                                not _has_citation(shown,
                                                  len(findings.sources))):
                            continue
                        started = True
                        sent = len(shown) - len(shown.lstrip())
                    unfinished = _UNFINISHED.search(shown, sent)
                    end = unfinished.start() if unfinished else len(shown)
                    if end > sent:
                        yield {"type": "delta", "text": shown[sent:end]}
                        sent = end
                message = stream.get_final_message()
                final, stop = _text_of(message), message.stop_reason
        except Exception as e:
            raise LLMError(f"LLM call failed: {e}") from e
        if stop in (None, "refusal"):
            raise LLMError(f"LLM reply is incomplete (stop_reason: {stop})")
        shown = _replace_markers(text, tables, done=True)
        if started and len(shown) > sent:
            yield {"type": "delta", "text": shown[sent:]}
        reply = _replace_markers(final, tables, done=True)
        if _KEYWORD.match(reply.lstrip()):
            reply = _replace_markers(final, {}, done=True)
        answer = Agent._finish(q, reply, findings.sources, findings.tool_calls,
                               self._major)
        yield {"type": "done", "answer": replace(answer, raw=final)}
