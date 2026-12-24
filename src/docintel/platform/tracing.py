"""Tracing: one request = one trace, one step = one span. Spans carry time, tokens and cost.

Small on purpose, so you can read it. The shape matches OpenTelemetry (trace, span, attributes). Somebody else can follow along:
langfuse.py does, when it has a key. The rest of the code never notices.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Protocol

log = logging.getLogger("docintel")


@dataclass
class Span:
    name: str
    start_ms: int
    ms: int = 0
    depth: int = 0
    attributes: dict = field(default_factory=dict)


@dataclass
class Trace:
    name: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    started: float = field(default_factory=time.perf_counter)
    spans: list[Span] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    question: str = ""
    answer: str = ""
    about: dict = field(default_factory=dict)        # who asked: user, company

    @property
    def ms(self) -> int:
        return int((time.perf_counter() - self.started) * 1000)

    def as_dict(self) -> dict:
        return {
            "id": self.id, "name": self.name, "ms": self.ms, "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens, "cost_usd": round(self.cost_usd, 6),
            "spans": [vars(s) for s in sorted(self.spans, key=lambda s: s.start_ms)],
        }


_current: ContextVar[Trace | None] = ContextVar("trace", default=None)
_depth: ContextVar[int] = ContextVar("depth", default=0)          # per thread, because some steps run side by side


class Follower(Protocol):
    def trace(self, t: Trace): ...
    def span(self, s: Span): ...
    def score(self, trace_id: str, name: str, value: float, comment: str = "") -> None: ...


class Nobody:
    """The default. Traces go to the log and to our own table, and nowhere else."""

    def trace(self, t: Trace):
        return nullcontext()

    def span(self, s: Span):
        return nullcontext()

    def score(self, trace_id: str, name: str, value: float, comment: str = "") -> None:
        pass


_follower: Follower = Nobody()


def follow(follower: Follower) -> None:
    global _follower
    _follower = follower


def score(trace_id: str, name: str, value: float, comment: str = "") -> None:
    _follower.score(trace_id, name, value, comment)


def current() -> Trace | None:
    return _current.get()


@contextmanager
def trace(name: str, **about: str) -> Iterator[Trace]:
    t = Trace(name, about=about)
    token = _current.set(t)
    try:
        with _follower.trace(t):
            yield t
    finally:
        _current.reset(token)
        # One JSON line per request. CloudWatch and every other log tool can filter on these keys.
        log.info(json.dumps({"event": "trace", **{k: v for k, v in t.as_dict().items() if k != "spans"}}))


@contextmanager
def span(name: str, **attributes) -> Iterator[Span]:
    t = _current.get() or Trace("untraced")
    s = Span(name, start_ms=t.ms, depth=_depth.get(), attributes=attributes)
    t.spans.append(s)
    token = _depth.set(s.depth + 1)
    try:
        with _follower.span(s):
            try:
                yield s
            except Exception as e:
                s.attributes["error"] = f"{type(e).__name__}: {e}"[:300]
                raise
    finally:
        _depth.reset(token)
        s.ms = t.ms - s.start_ms


def add_usage(input_tokens: int, output_tokens: int, cost: float) -> None:
    if t := _current.get():
        t.input_tokens += input_tokens
        t.output_tokens += output_tokens
        t.cost_usd += cost
