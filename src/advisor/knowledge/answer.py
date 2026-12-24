"""Answer generation with citations and refusals."""

from __future__ import annotations

import re
from dataclasses import dataclass

from advisor.majors import _CS

from .retriever import Retrieved


def _refusal_message(major) -> str:
    return ("I can't answer that reliably from the information I have. "
            f"Please contact {major.adviser}.")


REFUSAL_MESSAGE = _refusal_message(_CS)

SYSTEM_PROMPT = """You are an academic advising assistant for the University of Washington Allen School CS B.S. program.

Rules:
- Answer ONLY from the numbered sources provided in the user message. Do not use outside knowledge.
- After each claim, add a citation like [1] or [2] naming the source that supports it.
- Never make up courses, rules, requirements, deadlines or numbers. If a detail is not in the sources, do not state it.
- If the sources do not contain the answer, or the question needs the student's personal records or an adviser action (such as add codes, petitions, holds, GPA or transcript), reply with the single word REFUSE at the start of your reply, optionally followed by a short reason, and nothing else.
- Be concise."""


@dataclass(frozen=True)
class Answer:
    question: str
    answer: str
    refused: bool
    refusal_reason: str | None
    citations: list[Retrieved]
    retrieved: list[Retrieved]
    raw: str | None


def build_sources(chunks) -> str:
    return "\n\n".join(
        f"[{i}] {c.title} ({c.source})\n{c.text}" for i, c in enumerate(chunks, 1)
    )


def _refused(q, reason, retrieved, raw) -> Answer:
    return Answer(q, REFUSAL_MESSAGE, True, reason, [], retrieved, raw)


def answer_question(question: str, retriever, llm) -> Answer:
    if not isinstance(question, str):
        raise ValueError("question must be a str")
    q = question.strip()
    if not q or len(q) > 1000:
        raise ValueError("question must be 1-1000 characters")
    retrieved = retriever.retrieve(q)
    if not retrieved:
        return _refused(q, "no_sources", retrieved, None)
    user = "Question: " + q + "\n\nSources:\n" + build_sources([r.chunk for r in retrieved])
    raw = llm(SYSTEM_PROMPT, user)
    if raw.strip().startswith("REFUSE"):
        return _refused(q, "llm", retrieved, raw)
    order = []
    for m in re.finditer(r"\[(\d+)\]", raw):
        if len(m.group(1)) > 9:
            continue
        n = int(m.group(1))
        if 1 <= n <= len(retrieved) and n not in order:
            order.append(n)
    if not order:
        return _refused(q, "uncited", retrieved, raw)
    return Answer(q, raw.strip(), False, None, [retrieved[n - 1] for n in order],
                  retrieved, raw)
