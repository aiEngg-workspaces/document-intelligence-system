"""Uploading, listing and deleting documents. The API calls this; the worker does the slow part later."""

from __future__ import annotations

import re

import pypdfium2 as pdfium

from ..config import Settings
from ..db import Database
from ..domain import Status, User
from ..ports import Job, JobQueue, ObjectStore
from .parse import picture


class NotFound(LookupError):
    pass


class DocumentService:
    def __init__(self, db: Database, store: ObjectStore, queue: JobQueue, settings: Settings):
        self.db, self.store, self.queue, self.settings = db, store, queue, settings

    def start_upload(self, user: User, name: str, sha256: str, size: int) -> dict:
        """Register the file and hand back a link to upload it to. The same file twice returns the same document."""
        if not re.fullmatch(r"[0-9a-f]{64}", sha256):
            raise ValueError("sha256 must be 64 hex characters")
        if not name.lower().endswith(".pdf"):
            raise ValueError("Only PDF files are supported")
        if not 0 < size <= self.settings.max_upload_mb * 1_000_000:
            raise ValueError(f"The file must be under {self.settings.max_upload_mb} MB")
        safe = re.sub(r"[^\w.\-]+", "-", name)[-100:]
        with self.db.tenant(user.tenant_id) as tx:
            row = tx.one("insert into documents (tenant_id, name, sha256, storage_key) values (%(t)s, %(n)s, %(h)s, '') "
                         "on conflict (tenant_id, sha256) do nothing returning id", t=user.tenant_id, n=safe, h=sha256)
            if row is None:
                old = tx.one("select id, name, status, storage_key from documents where sha256 = %(h)s", h=sha256)
                if old["status"] != Status.UPLOADING:
                    return {"document_id": old["id"], "status": old["status"], "duplicate": True, "upload": None}
                row, key = {"id": old["id"]}, old["storage_key"]     # an earlier upload that never finished
            else:
                key = f"{user.tenant_id}/{row['id']}/{safe}"
                tx.all("update documents set storage_key = %(k)s where id = %(id)s::uuid", k=key, id=row["id"])
        link = self.store.upload_link(key, sha256, size)
        return {"document_id": row["id"], "status": Status.UPLOADING, "duplicate": False, "upload": {"url": link.url, "headers": link.headers}}

    def mark_arrived(self, tenant_id: str, document_id: str) -> bool:
        with self.db.tenant(tenant_id) as tx:
            return bool(tx.one("update documents set status = 'queued', updated_at = now() "
                               "where id = %(id)s::uuid and status = 'uploading' returning id", id=document_id))

    def uploaded(self, tenant_id: str, document_id: str) -> None:
        """The file has arrived in storage. Queue the slow work and return at once."""
        if self.mark_arrived(tenant_id, document_id):
            self.queue.send(Job(tenant_id, document_id))

    def reprocess(self, user: User, document_id: str) -> None:
        with self.db.tenant(user.tenant_id) as tx:
            row = tx.one("update documents set status = 'queued', error = '', updated_at = now() "
                         "where id = %(id)s::uuid and status in ('ready', 'needs_review', 'failed') returning id", id=document_id)
        if row is None:
            raise NotFound(document_id)
        self.queue.send(Job(user.tenant_id, document_id))

    def list(self, user: User) -> list[dict]:
        with self.db.tenant(user.tenant_id) as tx:
            rows = tx.all("select id, name, status, pages, error, created_at, '' as doc_type, '' as supplier, true as current from documents order by name")
        return rows

    def get(self, user: User, document_id: str) -> dict:
        with self.db.tenant(user.tenant_id) as tx:
            doc = tx.one("select id, name, status, pages, error, created_at, '' as doc_type from documents "
                         "where id = %(id)s::uuid", id=document_id)
            if doc is None:
                raise NotFound(document_id)      # another tenant's document looks exactly like one that does not exist
            chunks = tx.all("select ordinal, page, section, text, context from chunks "
                            "where document_id = %(id)s::uuid and chunker = 'smart' order by ordinal", id=document_id)
        return {**doc, "extraction": None, "chunks": chunks, "links": []}

    def file(self, user: User, document_id: str) -> tuple[str, bytes]:
        with self.db.tenant(user.tenant_id) as tx:
            doc = tx.one("select name, storage_key from documents where id = %(id)s::uuid", id=document_id)
        if doc is None:
            raise NotFound(document_id)
        return doc["name"], self.store.get(doc["storage_key"])

    def page_image(self, user: User, document_id: str, page: int) -> bytes:
        """One page as a picture, so people can check an answer against the original."""
        _, data = self.file(user, document_id)
        try:
            return picture(data, page - 1, dpi=110)
        except (IndexError, pdfium.PdfiumError) as e:
            raise NotFound(f"{document_id} page {page}") from e

    def delete(self, user: User, document_id: str) -> None:
        """Remove the file and everything we derived from it: chunks and vectors."""
        with self.db.tenant(user.tenant_id) as tx:
            doc = tx.one("delete from documents where id = %(id)s::uuid returning storage_key", id=document_id)
        if doc is None:
            raise NotFound(document_id)
        self.store.delete(doc["storage_key"])
