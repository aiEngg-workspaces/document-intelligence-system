"""Semantic cache: if someone in the same company just asked the same thing, reuse the answer.

Three rules keep it safe:
  - it is per tenant (row-level security), because a shared cache is a data leak
  - the key includes library_version, so any change to the documents makes old answers unreachable
  - the numbers and codes in both questions must match, because "INV-2071" and "INV-2098" look almost the same to an embedding
"""

from __future__ import annotations

import re

from ..db import Database, as_json, vector
from ..domain import Answer
from ..platform.tracing import span


def _codes(text: str) -> set[str]:
    return set(re.findall(r"[\w\-]*\d[\w\-]*", text.lower()))


class AnswerCache:
    def __init__(self, db: Database, similarity: float, enabled: bool = True):
        self.db, self.similarity, self.enabled = db, similarity, enabled

    def _version(self, tx) -> str:
        row = tx.one("select count(*) as n, coalesce(max(updated_at)::text, '') as latest from documents where status in ('ready','needs_review')")
        return f"{row['n']}|{row['latest']}"

    def get(self, tenant: str, strategy: str, question: str, embedding: list[float]) -> Answer | None:
        if not self.enabled:
            return None
        with span("cache:look") as s, self.db.tenant(tenant) as tx:
            row = tx.one("select question, answer, 1 - (embedding <=> %(v)s::vector) as similarity from answer_cache "
                         "where strategy = %(s)s and library_version = %(ver)s order by embedding <=> %(v)s::vector limit 1",
                         v=vector(embedding), s=strategy, ver=self._version(tx))
            hit = bool(row) and row["similarity"] >= self.similarity and _codes(row["question"]) == _codes(question)
            s.attributes |= {"hit": hit, "similarity": round(row["similarity"], 3) if row else None}
        return Answer(**as_json(row["answer"])).model_copy(update={"cached": True}) if hit else None

    def put(self, tenant: str, strategy: str, question: str, embedding: list[float], answer: Answer) -> None:
        if not self.enabled or answer.abstained or answer.warnings or answer.approval:
            return                                     # only keep answers we would be happy to give twice
        with self.db.tenant(tenant) as tx:
            tx.all("insert into answer_cache (tenant_id, strategy, library_version, question, embedding, answer) "
                   "values (%(t)s, %(s)s, %(ver)s, %(q)s, %(v)s::vector, %(a)s::jsonb)",
                   t=tenant, s=strategy, ver=self._version(tx), q=question, v=vector(embedding), a=answer.model_dump_json())
