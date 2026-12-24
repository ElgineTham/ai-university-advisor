"""Advisor agent: looks up what a question needs, for the orchestrator to write up.

Patch point for the Anthropic client: ``advisor.advisor_agent.anthropic``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Iterator

import anthropic

from advisor.agent import Source, ToolCall, _agent_prompt, _execute
from advisor.knowledge.errors import LLMError, LLMNotConfigured
from advisor.majors import _CS

__all__ = ["AdvisorAgent", "Findings", "ADVISOR_PROMPT"]

_DEFAULT_MODEL = "claude-sonnet-5-6"
_STAGES = {"make_plan": "plan", "get_course": "course",
           "get_unlocks": "course", "search_knowledge": "search"}

def _advisor_prompt(major) -> str:
    return _agent_prompt(major) + "\n\n" + (
        "In this step you only gather information; another agent writes the "
        "reply. Call every tool needed for a complete answer, following the "
        "rules above. When you have everything, reply with the single word "
        "DONE. Never write the answer itself.")


def _description(major) -> str:
    return (f"UW {major.short} advising: course facts, prerequisites and what "
            "a course unlocks, degree plans, degree requirements, policies and "
            "applying to the major.")


ADVISOR_PROMPT = _advisor_prompt(_CS)


@dataclass(frozen=True)
class Findings:
    sources: list[Source]
    tool_calls: list[ToolCall]
    step_limit: bool
    # A question for the student that needs no writing up.
    ask_student: str | None = None


def _question(tool_calls: list[ToolCall]) -> str | None:
    """The question to send as it is, if asking it is all there is to do."""
    if any(c.name != "make_plan" for c in tool_calls):
        return None
    # A successful result that asks nothing counts as a different answer.
    asked = {c.content.get("ask_student") for c in tool_calls if c.ok}
    return asked.pop() if len(asked) == 1 else None


class AdvisorAgent:
    name = "advisor"
    description = _description(_CS)

    def __init__(self, toolbox, client=None, model=None, max_tokens=4096,
                 max_steps=5):
        if client is None:
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise LLMNotConfigured("ANTHROPIC_API_KEY is not set")
            client = anthropic.Anthropic()
        self._toolbox = toolbox
        major = getattr(toolbox, "major", _CS)
        self._system = _advisor_prompt(major)
        self.description = _description(major)
        self._client = client
        self._model = (model or os.environ.get("ADVISOR_AGENT_MODEL")
                       or _DEFAULT_MODEL)
        self._max_tokens = max_tokens
        self._max_steps = max_steps

    @property
    def model(self) -> str:
        return self._model

    def _call(self, messages):
        try:
            return self._client.messages.create(
                model=self._model,
                max_tokens=self._max_tokens,
                system=self._system,
                tools=self._toolbox.schemas(),
                messages=messages,
                output_config={"effort": "low"},
            )
        except Exception as e:
            raise LLMError(f"LLM call failed: {e}") from e

    def gather(self, messages: list[dict]) -> Iterator[str | Findings]:
        """Yield the stage of each tool before it runs, then the Findings."""
        messages = list(messages)
        sources: list[Source] = []
        tool_calls: list[ToolCall] = []
        rounds = 0
        last_stage = None
        while True:
            resp = self._call(list(messages))
            uses = [b for b in resp.content
                    if getattr(b, "type", None) == "tool_use"]
            if not uses or rounds == self._max_steps:
                yield Findings(sources, tool_calls, bool(uses))
                return
            results = []
            for b in uses:
                stage = _STAGES.get(b.name)
                if stage and stage != last_stage:
                    last_stage = stage
                    yield stage
                content, is_err = _execute(self._toolbox, b, sources,
                                           tool_calls)
                results.append({"type": "tool_result", "tool_use_id": b.id,
                                "content": content, "is_error": is_err})
            # Sent back unchanged: thinking blocks must not be edited.
            messages.append({"role": "assistant", "content": resp.content})
            messages.append({"role": "user", "content": results})
            rounds += 1
            question = _question(tool_calls)
            if question is not None:
                yield Findings(sources, tool_calls, False, question)
                return
