"""Upload, list, read and delete documents."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from ..adapters.storage import LocalStore
from .deps import CurrentUser, Reviewer, Wired

router = APIRouter()


class NewUpload(BaseModel):
    name: str
    sha256: str
    size: int


@router.post("/api/documents", status_code=201)
def start_upload(body: NewUpload, app: Wired, user: CurrentUser) -> dict:
    return app.documents.start_upload(user, body.name, body.sha256, body.size)


@router.get("/api/documents")
def list_documents(app: Wired, user: CurrentUser) -> list[dict]:
    return app.documents.list(user)


@router.get("/api/documents/{document_id}")
def get_document(document_id: str, app: Wired, user: CurrentUser) -> dict:
    return app.documents.get(user, document_id)


@router.get("/api/documents/{document_id}/file")
def get_file(document_id: str, app: Wired, user: CurrentUser) -> Response:
    name, data = app.documents.file(user, document_id)
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}"'})


@router.get("/api/documents/{document_id}/pages/{page}")
def get_page(document_id: str, page: int, app: Wired, user: CurrentUser) -> Response:
    return Response(app.documents.page_image(user, document_id, page), media_type="image/png", headers={"Cache-Control": "private, max-age=600"})


@router.post("/api/documents/{document_id}/reprocess", status_code=202)
def reprocess(document_id: str, app: Wired, user: Reviewer) -> dict:
    app.documents.reprocess(user, document_id)
    return {"status": "queued"}


@router.delete("/api/documents/{document_id}", status_code=204)
def delete_document(document_id: str, app: Wired, user: Reviewer) -> None:
    app.documents.delete(user, document_id)


@router.put("/uploads/{key:path}")
async def receive_file(key: str, expires: int, signature: str, request: Request, app: Wired) -> dict:
    """The laptop's stand-in for S3: it checks the signed link, stores the file and announces that it arrived.

    With STORAGE=s3 this route is not used. The browser uploads to S3, and S3 puts the event on the queue by itself.
    """
    if int(request.headers.get("content-length", 0)) > app.settings.max_upload_mb * 1_000_000:
        raise HTTPException(413, "The file is too large")
    data = await request.body()
    if not isinstance(app.store, LocalStore) or not app.store.verify(key, data, expires, signature):
        raise HTTPException(403, "This upload link is not valid for this file")
    app.store.put(key, data)
    tenant_id, document_id, _ = key.split("/", 2)
    app.documents.uploaded(tenant_id, document_id)
    return {"status": "queued"}
