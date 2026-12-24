"""The pipeline: one document, five stages, in order. Each stage is a plain method you can test alone.

parse -> understand -> chunk -> embed -> save

Running it twice gives the same result, because save() replaces a document's rows in one transaction.
That one property is what makes "just retry it" a safe answer to almost every failure.
"""

from __future__ import annotations

import json

from ..config import Settings
from ..db import Database, vector
from ..domain import NEXT, DocType, Issue, Status
from ..models.gateway import Gateway
from ..platform.tracing import span
from ..ports import Embedder, ObjectStore, Ocr
from .chunk import fixed_chunks, smart_chunks
from .link import link_document
from .parse import parse_pdf
from .understand import classify, confidence, describe, extract, validate


class Pipeline:
    def __init__(self, db: Database, store: ObjectStore, ocr: Ocr, llm: Gateway, embedder: Embedder, settings: Settings, figures: Ocr | None = None):
        self.db, self.store, self.ocr, self.figures = db, store, ocr, figures
        self.llm, self.embedder, self.settings = llm, embedder, settings

    def run(self, tenant_id: str, document_id: str) -> Status:
        with self.db.tenant(tenant_id) as tx:
            doc = tx.one("select id, name, storage_key, status from documents where id = %(id)s::uuid", id=document_id)
        if doc is None:
            return Status.FAILED                         # deleted while it waited in the queue

        self._move(tenant_id, document_id, Status.PARSING)
        with span("parse") as s:
            pages = parse_pdf(self.store.get(doc["storage_key"]), self.ocr, self.settings.max_pages, figures=self.figures)
            s.attributes |= {"pages": len(pages), "ocr_pages": sum(p.method == "ocr" for p in pages),
                             "figure_pages": sum(p.method == "text+figure" for p in pages)}

        self._move(tenant_id, document_id, Status.UNDERSTANDING)
        with span("understand") as s:
            kind = classify(self.llm, pages)
            data = extract(self.llm, kind.doc_type, pages)
            scores = confidence(data, pages)
            issues = validate(kind.doc_type, data, scores, self.settings.review_below)
            if any("hidden_text" in p.warnings for p in pages):
                issues.append(Issue(field="document", severity="warning", message="Hidden text was found and removed"))
            for p in pages:
                if "picture_not_read" in p.warnings:
                    issues.append(Issue(field="document", severity="warning", message=f"A picture on page {p.number} was not read"))
            s.attributes |= {"doc_type": kind.doc_type, "issues": len(issues)}

        self._move(tenant_id, document_id, Status.INDEXING)
        with span("index") as s:
            chunks = smart_chunks(pages, describe(kind.doc_type, doc["name"], data)) + fixed_chunks(pages)
            vectors = self.embedder.documents([c.indexed_text for c in chunks])
            s.attributes["chunks"] = len(chunks)

        status = Status.NEEDS_REVIEW if issues else Status.READY
        self._save(tenant_id, document_id, kind.doc_type, data, scores, issues, pages, chunks, vectors, status)
        return status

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

    def _save(self, tenant_id, document_id, doc_type: DocType, data, scores, issues, pages, chunks, vectors, status) -> None:
        with self.db.tenant(tenant_id) as tx:            # all of it, or none of it
            tx.all("delete from chunks where document_id = %(id)s::uuid", id=document_id)
            for c, v in zip(chunks, vectors, strict=True):
                tx.all("insert into chunks (tenant_id, document_id, chunker, ordinal, page, section, text, context, embedding) "
                       "values (%(t)s, %(id)s::uuid, %(chunker)s, %(ordinal)s, %(page)s, %(section)s, %(text)s, %(context)s, %(v)s::vector)",
                       t=tenant_id, id=document_id, chunker=c.chunker, ordinal=c.ordinal, page=c.page, section=c.section,
                       text=c.text, context=c.context, v=vector(v))
            tx.all("insert into extractions (document_id, tenant_id, doc_type, data, confidence, issues) "
                   "values (%(id)s::uuid, %(t)s, %(type)s, %(data)s::jsonb, %(conf)s::jsonb, %(issues)s::jsonb) "
                   "on conflict (document_id) do update set doc_type = excluded.doc_type, data = excluded.data, "
                   "confidence = excluded.confidence, issues = excluded.issues, reviewed_by = '', updated_at = now()",
                   id=document_id, t=tenant_id, type=doc_type, data=json.dumps(data), conf=json.dumps(scores),
                   issues=json.dumps([i.model_dump() for i in issues]))
            tx.all("update documents set status = %(s)s, pages = %(p)s, doc_type = %(type)s, supplier = %(sup)s, "
                   "title = %(title)s, updated_at = now() where id = %(id)s::uuid",
                   s=status, p=len(pages), type=doc_type, sup=data.get("supplier") or "",
                   title=data.get("title") or "", id=document_id)
            link_document(tx, document_id)
