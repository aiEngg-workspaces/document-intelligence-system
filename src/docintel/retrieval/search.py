"""The building blocks of search. Every strategy in strategies.py is a different way to combine these.

Every query here runs inside db.tenant(...), so row-level security applies to all of them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..db import Database, vector
from ..domain import DocType, Hit
from ..platform.tracing import span

COLUMNS = "c.id as chunk_id, c.document_id, d.name as document, d.doc_type, c.page, c.section, c.text, c.context"


@dataclass
class Filters:
    doc_types: list[str] = field(default_factory=list)
    suppliers: list[str] = field(default_factory=list)
    current_only: bool = False            # skip policies that a newer version replaced

    def sql(self) -> tuple[str, dict]:
        where, params = "", {}
        if self.doc_types:
            where += " and d.doc_type = any(string_to_array(%(doc_types)s, '|'))"
            params["doc_types"] = "|".join(self.doc_types)
        if self.suppliers:
            where += " and lower(d.supplier) = any(string_to_array(%(suppliers)s, '|'))"
            params["suppliers"] = "|".join(s.lower() for s in self.suppliers)
        if self.current_only:
            where += " and d.current"
        return where, params


class Search:
    def __init__(self, db: Database):
        self.db = db

    def by_meaning(self, tenant: str, embedding: list[float], limit: int, chunker: str = "smart",
                   filters: Filters | None = None) -> list[Hit]:
        where, params = (filters or Filters()).sql()
        with span("search:vector") as s, self.db.tenant(tenant) as tx:
            rows = tx.all(f"select {COLUMNS}, 1 - (c.embedding <=> %(v)s::vector) as score "
                          f"from chunks c join documents d on d.id = c.document_id where c.chunker = %(chunker)s{where} "
                          "order by c.embedding <=> %(v)s::vector limit %(n)s",
                          v=vector(embedding), n=limit, chunker=chunker, **params)
            s.attributes["hits"] = len(rows)
        return [Hit(**r, found_by=["vector"]) for r in rows]

    def by_words(self, tenant: str, question: str, limit: int, filters: Filters | None = None) -> list[Hit]:
        """Postgres full-text search. Any word may match; ts_rank_cd puts the best matches first.

        This is keyword ranking, but not true BM25: it does not give rare words extra weight.
        For BM25, use OpenSearch or a Postgres extension that adds it.
        """
        where, params = (filters or Filters()).sql()
        with span("search:keyword") as s, self.db.tenant(tenant) as tx:
            rows = tx.all(
                f"""
                with q as (select to_tsquery('english', coalesce(string_agg(quote_literal(lexeme), ' | '), '')) as query
                           from unnest(to_tsvector('english', %(q)s)))
                select {COLUMNS}, ts_rank_cd(c.words, q.query, 1) as score
                from q, chunks c join documents d on d.id = c.document_id
                where c.chunker = 'smart' and c.words @@ q.query{where}
                order by score desc, c.id limit %(n)s
                """, q=question, n=limit, **params)
            s.attributes["hits"] = len(rows)
        return [Hit(**r, found_by=["keyword"]) for r in rows]

    def linked(self, tenant: str, document_ids: list[str], embedding: list[float], limit: int = 2) -> list[Hit]:
        """Follow the links: from a contract to the amendments that change it. Closest to the question first."""
        if not document_ids:
            return []
        with span("search:links") as s, self.db.tenant(tenant) as tx:
            rows = tx.all(f"select {COLUMNS}, 1 - (c.embedding <=> %(v)s::vector) as score from links l join documents d on d.id = l.from_id "
                          "join chunks c on c.document_id = d.id and c.chunker = 'smart' "
                          "where l.kind = 'amends' and l.to_id = any(string_to_array(%(ids)s, ',')::uuid[]) order by score desc limit %(n)s",
                          ids=",".join(set(document_ids)), v=vector(embedding), n=limit)
            s.attributes["hits"] = len(rows)
        return [Hit(**r, found_by=["link"]) for r in rows]

    def everything(self, tenant: str, max_chars: int) -> list[Hit]:
        """The whole library, for the long-context strategy. Stops at max_chars."""
        with span("load:all") as s, self.db.tenant(tenant) as tx:
            rows = tx.all(f"select {COLUMNS}, 0.0 as score from chunks c join documents d on d.id = c.document_id "
                          "where c.chunker = 'smart' order by d.name, c.ordinal")
            s.attributes["chunks"] = len(rows)
        out, used = [], 0
        for r in rows:
            used += len(r["text"])
            if used > max_chars:
                break
            out.append(Hit(**r, found_by=["all"]))
        return out

    def suppliers(self, tenant: str) -> list[str]:
        with self.db.tenant(tenant) as tx:
            return [r["supplier"] for r in tx.all("select distinct supplier from documents where supplier <> ''")]


def fuse(lists: list[list[Hit]], k: int = 60) -> list[Hit]:
    """Reciprocal rank fusion. Scores from different searches cannot be compared, but positions can.

    A chunk earns 1 / (k + position) from every list it appears in.
    """
    points: dict[int, float] = {}
    best: dict[int, Hit] = {}
    for hits in lists:
        for position, hit in enumerate(hits, start=1):
            points[hit.chunk_id] = points.get(hit.chunk_id, 0) + 1 / (k + position)
            if hit.chunk_id in best:
                best[hit.chunk_id].found_by = sorted({*best[hit.chunk_id].found_by, *hit.found_by})
            else:
                best[hit.chunk_id] = hit.model_copy(deep=True)
    ranked = sorted(best.values(), key=lambda h: points[h.chunk_id], reverse=True)
    return [h.model_copy(update={"score": points[h.chunk_id]}) for h in ranked]


def understand_question(question: str, known_suppliers: list[str]) -> Filters:
    """Read the obvious filters out of the question. Plain code: free, instant and easy to test."""
    q = question.lower()
    words = set(re.findall(r"[\w&]+", q))
    # The full name wins. A first name alone ("the Brightwell deal") may match several companies, so it is only a second choice.
    suppliers = [s for s in known_suppliers if s.lower() in q] or [s for s in known_suppliers if s.lower().split()[0] in words]
    return Filters(suppliers=suppliers, current_only=not any(y in q for y in ("2024", "2025", "last year", "previous", "old ")))


DOC_TYPES = {t.value for t in DocType}
