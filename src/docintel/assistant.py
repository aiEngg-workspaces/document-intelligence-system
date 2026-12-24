"""The front desk. Every question goes through the same steps, whatever happens behind them.

check the question -> look in the cache -> answer (lookup, or the agent) -> save the trace
"""

from __future__ import annotations

import json
from collections.abc import Callable

from .agents.graph import build_graph
from .answering.answerer import answer
from .answering.checks import check_question
from .config import Settings
from .db import Database
from .domain import Answer, User
from .models.gateway import Gateway
from .platform.cache import AnswerCache
from .platform.redact import redact
from .platform.tracing import Trace, score, trace
from .retrieval.strategies import Retriever, retrieve


def _nothing(_) -> None: ...


class Assistant:
    def __init__(self, db: Database, llm: Gateway, retriever: Retriever, cache: AnswerCache, settings: Settings):
        self.db, self.llm, self.retriever, self.cache, self.settings = db, llm, retriever, cache, settings

    def ask(self, user: User, question: str, strategy: str = "auto", use_cache: bool = True,
            on_token: Callable[[str], None] = _nothing, on_step: Callable[[dict], None] = _nothing) -> Answer:
        """strategy "auto" lets the router choose. Any other name runs that one, which is how we compare them."""
        question = check_question(question)
        with trace("ask", user=user.id, company=user.tenant_id, strategy=strategy) as t:
            embedding = self.retriever.embedder.query(question)
            result = self.cache.get(user.tenant_id, strategy, question, embedding) if use_cache else None
            if result:
                on_token(result.text)
            else:
                result = self._answer(user, question, strategy, on_token, on_step)
                if use_cache:
                    self.cache.put(user.tenant_id, strategy, question, embedding, result)
            t.question, t.answer = question, result.text
            result = result.model_copy(update={"trace_id": t.id, "cost_usd": round(t.cost_usd, 6), "latency_ms": t.ms})
        self._save_trace(user, question, t)
        score(t.id, "grounded", float(result.grounded), "; ".join(result.warnings))      # no quality number without its trace
        return result

    def _answer(self, user: User, question: str, strategy: str, on_token, on_step) -> Answer:
        if strategy in ("auto", "agent"):
            graph = build_graph(user, self.db, self.llm, self.retriever, self.settings.agent_max_steps,
                                self.settings.default_strategy, on_token, on_step)
            return graph.invoke({"question": question}, {"recursion_limit": 2 * self.settings.agent_max_steps + 10})["answer"]
        hits = retrieve(self.retriever, strategy, user.tenant_id, question)
        on_step({"kind": "search", "strategy": strategy, "found": [f"{h.document} p.{h.page}" for h in hits[:8]]})
        return answer(self.llm, question, hits, on_token).model_copy(update={"strategy": strategy})

    def _save_trace(self, user: User, question: str, t: Trace) -> None:
        body = t.as_dict()
        with self.db.tenant(user.tenant_id) as tx:
            tx.all("insert into traces (id, tenant_id, user_id, name, question, body, ms, cost_usd) "
                   "values (%(id)s, %(t)s, %(u)s, %(n)s, %(q)s, %(b)s::jsonb, %(ms)s, %(c)s)",
                   id=t.id, t=user.tenant_id, u=user.id, n=t.name, q=redact(question), b=redact(json.dumps(body)), ms=body["ms"], c=body["cost_usd"])
