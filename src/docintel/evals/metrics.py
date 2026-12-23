"""How we score an answer. Code only: no model marks its own homework here.

recall     did search bring back the right page? (scored apart from the answer, so you know which half is broken)
mrr        how high was the first right page? 1st place = 1, 2nd = 0.5, 3rd = 0.33
correct    does the answer contain the facts it must contain, and none that it must not?
abstain    when the documents do not have the answer, did it say so?
"""

from __future__ import annotations

import re

from ..domain import Answer, Hit


def recall(hits: list[Hit], wanted: list[list]) -> float | None:
    if not wanted:
        return None
    got = {(h.document, h.page) for h in hits}
    return sum((d, p) in got for d, p in wanted) / len(wanted)


def reciprocal_rank(hits: list[Hit], wanted: list[list]) -> float | None:
    if not wanted:
        return None
    pages = {(d, p) for d, p in wanted}
    return next((1 / i for i, h in enumerate(hits, start=1) if (h.document, h.page) in pages), 0.0)


def contains(text: str, fact: str) -> bool:
    """"seven|7" means either one. Numbers are compared without commas, and 90 does not match 1990."""
    text = text.lower().replace(",", "")
    return any(re.search(rf"(?<![\w.]){re.escape(f.lower().replace(',', ''))}(?!\d)", text) for f in fact.split("|"))


def correct(answer: Answer, case: dict) -> bool:
    if any(contains(answer.text, bad) for bad in case["never"]):
        return False
    if case["abstain"]:
        return answer.abstained
    return not answer.abstained and all(contains(answer.text, fact) for fact in case["must"])


def field_accuracy(expected: dict, found: dict) -> tuple[int, int]:
    right = sum(_same(found.get(k), v) for k, v in expected.items())
    return right, len(expected)


def _same(a, b) -> bool:
    if isinstance(b, int | float):
        return isinstance(a, int | float) and abs(a - b) < 0.01
    return str(a or "").strip().lower().removeprefix("the ") == str(b).strip().lower().removeprefix("the ")
