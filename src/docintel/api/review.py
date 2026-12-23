"""Where people stay in charge: check the fields that failed a rule."""

from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..db import as_json
from ..ingestion.service import in_order
from .deps import CurrentUser, Reviewer, Wired

router = APIRouter()


class Review(BaseModel):
    changes: dict = {}                  # only the fields the person corrected


@router.get("/api/reviews")
def waiting(app: Wired, user: CurrentUser) -> dict:
    with app.db.tenant(user.tenant_id) as tx:
        docs = tx.all("select d.id, d.name, d.doc_type, e.data, e.confidence, e.issues from documents d "
                      "join extractions e on e.document_id = d.id where d.status = 'needs_review' order by d.updated_at")
    return {"documents": [{**d, "data": in_order(d["doc_type"], as_json(d["data"])), "confidence": as_json(d["confidence"]),
                           "issues": as_json(d["issues"])} for d in docs], "actions": []}


@router.post("/api/reviews/{document_id}")
def finish_review(document_id: str, body: Review, app: Wired, user: Reviewer) -> dict:
    """Save the corrected fields and mark the document as ready. The person's name stays on the record."""
    with app.db.tenant(user.tenant_id) as tx:
        row = tx.one("select data, confidence from extractions where document_id = %(id)s::uuid", id=document_id)
        if row is None:
            raise HTTPException(404, "Not found")
        data, scores = as_json(row["data"]), as_json(row["confidence"])
        unknown = set(body.changes) - set(data)
        if unknown:
            raise HTTPException(422, f"Unknown fields: {', '.join(sorted(unknown))}")
        tx.all("update extractions set data = %(d)s::jsonb, confidence = %(c)s::jsonb, issues = '[]', reviewed_by = %(u)s, "
               "updated_at = now() where document_id = %(id)s::uuid",
               d=json.dumps(data | body.changes), c=json.dumps(scores | dict.fromkeys(body.changes, 1.0)), u=user.id, id=document_id)
        moved = tx.one("update documents set status = 'ready', updated_at = now() "
                       "where id = %(id)s::uuid and status = 'needs_review' returning id", id=document_id)
        if moved is None:
            raise HTTPException(409, "This document is not waiting for review")
    return {"status": "ready"}


