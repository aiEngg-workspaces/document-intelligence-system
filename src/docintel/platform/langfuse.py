"""Every trace, also in Langfuse: an open-source place to look at them, compare them and score them.

tracing.py stays the only thing the rest of the code knows. When LANGFUSE_PUBLIC_KEY is set, this file follows along and
sends each step to Langfuse in the background, so a slow Langfuse never makes an answer slow.

What leaves this program: names, times, tokens, cost, the user and the company, what a tool was asked, the question and the answer.
redact.py takes out e-mail addresses, IBANs, card numbers and common phone numbers. It is a net with holes, not a wall.
What we never send: pages of documents, and the prompts that contain them. An answer can still repeat a value from a document.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager

from langfuse import Langfuse, propagate_attributes

from .redact import redact
from .tracing import Span, Trace

# Langfuse draws and filters steps by what kind of thing they are.
KINDS = {"model": "generation", "embed": "embedding", "search": "retriever", "retrieve": "retriever", "load": "retriever",
         "tool": "tool", "check": "guardrail", "grade": "evaluator"}


def _without_personal_data(*, data, **_):
    if isinstance(data, dict):
        return {k: _without_personal_data(data=v) for k, v in data.items()}
    return redact(data) if isinstance(data, str) else data


class LangfuseFollower:
    def __init__(self, public_key: str, secret_key: str, base_url: str, **options):
        self.client = Langfuse(public_key=public_key, secret_key=secret_key, base_url=base_url, mask=_without_personal_data, **options)
        self.on_lambda = "AWS_LAMBDA_FUNCTION_NAME" in os.environ

    @contextmanager
    def trace(self, t: Trace) -> Iterator[None]:
        who = {"user_id": t.about.get("user", ""), "tags": [v for k, v in t.about.items() if k != "user"]}
        same_id = {"trace_id": Langfuse.create_trace_id(seed=t.id)}
        try:
            with propagate_attributes(trace_name=t.name, **who), \
                 self.client.start_as_current_observation(name=t.name, trace_context=same_id) as root:
                try:
                    yield
                finally:
                    root.update(input=t.question or None, output=t.answer or None,
                                metadata={"trace_id": t.id, "ms": t.ms, "cost_usd": round(t.cost_usd, 6)})
        finally:
            if self.on_lambda:               # Lambda freezes the program after each request, and a frozen program sends nothing
                self.client.flush()

    @contextmanager
    def span(self, s: Span) -> Iterator[None]:
        kind = KINDS.get(s.name.split(":")[0], "span")
        with self.client.start_as_current_observation(name=s.name, as_type=kind) as step:
            try:
                yield
            finally:
                a = dict(s.attributes)
                error = a.pop("error", None)
                details = {}
                if kind in ("generation", "embedding"):
                    details = {"model": a.pop("model", None), "usage_details": {"input": a.pop("input_tokens", 0), "output": a.pop("output_tokens", 0)},
                               "cost_details": {"total": a.pop("cost_usd", 0.0)}}
                step.update(metadata=a or None, level="ERROR" if error else None,
                            status_message=error.split(":")[0] if error else None, **details)    # only the kind: the text can quote a document

    def score(self, trace_id: str, name: str, value: float, comment: str = "") -> None:
        """A number on a trace: was the answer right, was every number in a source. This is how traces become quality."""
        self.client.create_score(trace_id=Langfuse.create_trace_id(seed=trace_id), name=name, value=value, comment=comment or None)
        if self.on_lambda:
            self.client.flush()
