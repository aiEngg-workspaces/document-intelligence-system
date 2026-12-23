"""The pipeline: one document, four stages, in order.

parse -> chunk -> embed -> save

Running it twice gives the same result, because save() replaces a document's rows in one transaction.
That one property is what makes "just retry it" a safe answer to almost every failure.
"""

from __future__ import annotations

from ..config import Settings
from ..db import Database, vector
from ..domain import NEXT, Status
from ..platform.tracing import span
from ..ports import Embedder, ObjectStore
from .chunk import fixed_chunks, smart_chunks
from .parse import parse_pdf


class Pipeline:
    def __init__(self, db: Database, store: ObjectStore, embedder: Embedder, settings: Settings):
        self.db, self.store, self.embedder, self.settings = db, store, embedder, settings

    def run(self, tenant_id: str, document_id: str) -> Status:
        with self.db.tenant(tenant_id) as tx:
            doc = tx.one("select id, name, storage_key, status from documents where id = %(id)s::uuid", id=document_id)
        if doc is None:
            return Status.FAILED                         # deleted while it waited in the queue

        self._move(tenant_id, document_id, Status.PARSING)
        with span("parse") as s:
            pages = parse_pdf(self.store.get(doc["storage_key"]), self.settings.max_pages)
            s.attributes["pages"] = len(pages)

        self._move(tenant_id, document_id, Status.INDEXING)
        with span("index") as s:
            chunks = smart_chunks(pages, doc["name"]) + fixed_chunks(pages)
            vectors = self.embedder.documents([c.indexed_text for c in chunks])
            s.attributes["chunks"] = len(chunks)

        self._save(tenant_id, document_id, len(pages), chunks, vectors)
        return Status.READY

    def _move(self, tenant_id: str, document_id: str, to: Status) -> None:
        """Change status only along an allowed arrow. PARSING is also the restart point after a crash."""
        came_from = [s for s, nexts in NEXT.items() if to in nexts]
        if to == Status.PARSING:
            came_from += [Status.PARSING, Status.UNDERSTANDING, Status.INDEXING]
        with self.db.tenant(tenant_id) as tx:
            moved = tx.one("update documents set status = %(to)s, updated_at = now(), error = '' "
                           "where id = %(id)s::uuid and status = any(string_to_array(%(from)s, ',')) returning id",
                           **{"to": to, "id": document_id, "from": ",".join(came_from)})
        if moved is None:
            raise RuntimeError(f"Document {document_id} cannot move to {to}")

    def _save(self, tenant_id: str, document_id: str, pages: int, chunks, vectors) -> None:
        with self.db.tenant(tenant_id) as tx:            # all of it, or none of it
            tx.all("delete from chunks where document_id = %(id)s::uuid", id=document_id)
            for c, v in zip(chunks, vectors, strict=True):
                tx.all("insert into chunks (tenant_id, document_id, chunker, ordinal, page, section, text, context, embedding) "
                       "values (%(t)s, %(id)s::uuid, %(chunker)s, %(ordinal)s, %(page)s, %(section)s, %(text)s, %(context)s, %(v)s::vector)",
                       t=tenant_id, id=document_id, chunker=c.chunker, ordinal=c.ordinal, page=c.page, section=c.section,
                       text=c.text, context=c.context, v=vector(v))
            tx.all("update documents set status = 'ready', pages = %(p)s, updated_at = now() where id = %(id)s::uuid", p=pages, id=document_id)
