"""Checks around the model, in plain code: cheap, instant and impossible to talk out of.

A model can be persuaded. A regular expression cannot.
"""

from __future__ import annotations

import re

from ..domain import Citation, Hit

NOT_FOUND = "I could not find this in your documents."
MAX_QUESTION = 1000
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


class BadQuestion(ValueError):
    pass


def check_question(question: str) -> str:
    question = " ".join(question.split())
    if len(question) < 3:
        raise BadQuestion("Please ask a full question")
    if len(question) > MAX_QUESTION:
        raise BadQuestion(f"Please keep the question under {MAX_QUESTION} characters")
    return question


def _numbers(text: str) -> set[str]:
    """Compare values, not spellings: 7,646.40 and 7646.4 are the same number."""
    return {str(float(n.replace(",", ""))) for n in NUMBER.findall(text)}


def cited(answer: str, hits: list[Hit]) -> tuple[list[Citation], list[str]]:
    """Turn [2] markers into real citations. A marker that points at nothing is a warning."""
    used = list(dict.fromkeys(int(n) for n in re.findall(r"\[(\d+)\]", answer)))
    warnings = [f"The answer cites source {n}, which does not exist" for n in used if not 1 <= n <= len(hits)]
    out = [Citation(number=n, document_id=h.document_id, document=h.document, page=h.page, section=h.section, quote=h.text[:400])
           for n in used if 1 <= n <= len(hits) for h in [hits[n - 1]]]
    if not out:
        warnings.append("The answer has no source")
    return out, warnings


def ungrounded_numbers(answer: str, evidence: str, question: str = "") -> list[str]:
    """Numbers in the answer that appear nowhere in the evidence. The cheapest hallucination check there is."""
    known = _numbers(evidence) | _numbers(question)
    said = _numbers(re.sub(r"\[\d+\]", "", answer))
    return sorted(n.removesuffix(".0") for n in said if n not in known and float(n) >= 10)   # 1 to 9 are too common to mean anything
