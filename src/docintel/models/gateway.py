"""The model gateway: the only door to a language model.

Everything that is true for every model call lives here once: which model handles which task, retries,
the fallback model, the budget check, and counting tokens and dollars.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Iterator
from typing import Protocol

from langchain_core.messages import AIMessage, BaseMessage
from pydantic import BaseModel

from ..platform.tracing import add_usage, span
from .prices import cost_usd

# Easy, high-volume tasks go to the small model. Answers and agent reasoning go to the main one.
SMALL_TASKS = {"classify", "route", "grade", "rewrite", "rerank", "hyde"}


class Reply(BaseModel):
    text: str = ""
    input_tokens: int = 0
    output_tokens: int = 0


class LLM(Protocol):
    name: str

    def text(self, task: str, system: str, user: str, max_tokens: int, image: bytes | None = None) -> Reply: ...
    def stream(self, task: str, system: str, user: str, max_tokens: int, on_token: Callable[[str], None]) -> Reply: ...
    def structured[T: BaseModel](self, task: str, system: str, user: str, schema: type[T]) -> tuple[T, Reply]: ...
    def chat(self, messages: list[BaseMessage], tools: list) -> tuple[AIMessage, Reply]: ...


class ModelUnavailable(RuntimeError):
    pass


def worth_retrying(e: Exception) -> bool:
    """Busy, slow or broken servers may recover. A wrong key or a bad request will not."""
    status = getattr(e, "status_code", None)
    if status is None and isinstance(getattr(e, "response", None), dict):                 # AWS errors
        status = e.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    return "credentials" not in str(e).lower() and (status is None or status in (408, 409, 429) or status >= 500)


class Gateway:
    def __init__(self, main: LLM, small: LLM | None = None, fallback: LLM | None = None,
                 before_call: Callable[[], None] = lambda: None, after_call: Callable[[float], None] = lambda c: None,
                 retries: int = 2, sleep: Callable[[float], None] = time.sleep):
        self.main, self.small, self.fallback = main, small or main, fallback
        self.before_call, self.after_call = before_call, after_call
        self.retries, self.sleep = retries, sleep

    # ---- the four ways to use a model ----
    def text(self, task: str, system: str, user: str, max_tokens: int = 800, image: bytes | None = None) -> str:
        return self._call(task, lambda m: self._with_reply(m.text(task, system, user, max_tokens, image))).text

    def structured[T: BaseModel](self, task: str, system: str, user: str, schema: type[T]) -> T:
        return self._call(task, lambda m: m.structured(task, system, user, schema))

    def chat(self, messages: list[BaseMessage], tools: list) -> AIMessage:
        return self._call("agent", lambda m: m.chat(messages, tools))

    def stream(self, task: str, system: str, user: str, on_token: Callable[[str], None], max_tokens: int = 800) -> str:
        sent = False

        def forward(token: str) -> None:
            nonlocal sent
            sent = True
            on_token(token)

        # Once words are on the user's screen we cannot start over, so we stop retrying at that point.
        return self._call(task, lambda m: self._with_reply(m.stream(task, system, user, max_tokens, forward)),
                          may_retry=lambda: not sent).text

    # ---- what every call goes through ----
    @staticmethod
    def _with_reply(reply: Reply) -> tuple[Reply, Reply]:
        return reply, reply

    def _models(self, task: str) -> Iterator[LLM]:
        yield self.small if task in SMALL_TASKS else self.main
        if self.fallback:
            yield self.fallback

    def _call(self, task: str, use: Callable[[LLM], tuple], may_retry: Callable[[], bool] = lambda: True):
        self.before_call()                       # the daily budget check can stop us here
        last: Exception | None = None
        for model in self._models(task):
            for attempt in range(self.retries + 1):
                with span(f"model:{task}", model=model.name, attempt=attempt + 1) as s:
                    try:
                        result, reply = use(model)
                        cost = cost_usd(model.name, reply.input_tokens, reply.output_tokens)
                        s.attributes |= {"input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens,
                                         "cost_usd": round(cost, 6)}
                        add_usage(reply.input_tokens, reply.output_tokens, cost)
                        self.after_call(cost)
                        return result
                    except Exception as e:  # noqa: BLE001 - any provider error means "try again or switch"
                        last = e
                        s.attributes["error"] = f"{type(e).__name__}: {e}"[:300]
                if not may_retry():
                    raise ModelUnavailable("The answer was interrupted. Please ask again.") from last
                if not worth_retrying(last):
                    break                                # go straight to the fallback model
                if attempt < self.retries:
                    self.sleep(min(8, 0.5 * 2**attempt) * (0.5 + random.random() / 2))  # backoff with jitter
        raise ModelUnavailable(f"No model could handle '{task}': {last}") from last
