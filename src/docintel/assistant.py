"""The front desk. Every question goes through the same steps, whatever happens behind them.

check the question -> answer it (one search, or the agent) -> measure the time and the cost
"""

from __future__ import annotations

from collections.abc import Callable

from .agents.graph import build_graph
from .answering.answerer import answer
from .answering.checks import check_question
from .config import Settings
from .db import Database
from .domain import Answer, User
from .models.gateway import Gateway
from .platform.tracing import trace
from .retrieval.strategies import Retriever, retrieve


def _nothing(_) -> None: ...


class Assistant:
    def __init__(self, db: Database, llm: Gateway, retriever: Retriever, settings: Settings):
        self.db, self.llm, self.retriever, self.settings = db, llm, retriever, settings

    def ask(self, user: User, question: str, strategy: str = "auto",
            on_token: Callable[[str], None] = _nothing, on_step: Callable[[dict], None] = _nothing) -> Answer:
        """strategy "auto" lets the router choose. Any other name runs that one, which is how we compare them."""
        question = check_question(question)
        with trace("ask") as t:
            result = self._answer(user, question, strategy, on_token, on_step)
            return result.model_copy(update={"cost_usd": round(t.cost_usd, 6), "latency_ms": t.ms})

    def _answer(self, user: User, question: str, strategy: str, on_token, on_step) -> Answer:
        if strategy in ("auto", "agent"):
            graph = build_graph(user, self.db, self.llm, self.retriever, self.settings.agent_max_steps,
                                self.settings.default_strategy, on_token, on_step)
            return graph.invoke({"question": question}, {"recursion_limit": 2 * self.settings.agent_max_steps + 10})["answer"]
        hits = retrieve(self.retriever, strategy, user.tenant_id, question)
        on_step({"kind": "search", "strategy": strategy, "found": [f"{h.document} p.{h.page}" for h in hits[:8]]})
        return answer(self.llm, question, hits, on_token).model_copy(update={"strategy": strategy})

