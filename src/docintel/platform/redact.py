"""Take personal data out of anything we store for debugging. Logs live longer than anyone remembers."""

from __future__ import annotations

import re

PATTERNS = [
    ("email", re.compile(r"[\w.+\-]+@[\w\-]+\.[\w.\-]+")),
    ("iban", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,4})?\b")),
    ("card", re.compile(r"\b(?:\d[ \-]?){13,16}\b")),
    ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("phone", re.compile(r"(?<![\w\-.])\+?\d{1,3}[ \-.]\(?\d{2,4}\)?[ \-.]\d{3,4}[ \-.]?\d{3,4}\b")),
]


def redact(text: str) -> str:
    for name, pattern in PATTERNS:
        text = pattern.sub(f"[{name}]", text)
    return text
