"""Where people stay in charge: check extracted fields, and approve or reject what the agent proposes."""

from __future__ import annotations

import json
from typing import Literal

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
        actions = tx.all("select id, kind, payload, status, asked_by, decided_by, created_at from approvals "
                         "order by (status = 'pending') desc, created_at desc limit 20")
    return {"documents": [{**d, "data": in_order(d["doc_type"], as_json(d["data"])), "confidence": as_json(d["confidence"]),
                           "issues": as_json(d["issues"])} for d in docs],
            "actions": [{**a, "payload": as_json(a["payload"])} for a in actions]}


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


@router.post("/api/approvals/{approval_id}/{decision}")
def decide(approval_id: str, decision: Literal["approve", "reject"], app: Wired, user: Reviewer) -> dict:
    """The only place where a proposed action becomes real. Each one can be decided once."""
    with app.db.tenant(user.tenant_id) as tx:
        row = tx.one("update approvals set status = %(s)s, decided_by = %(u)s where id = %(id)s::uuid and status = 'pending' "
                     "returning kind, payload", s="approved" if decision == "approve" else "rejected", u=user.id, id=approval_id)
    if row is None:
        raise HTTPException(409, "Already decided, or not found")
    # A real system would now email the supplier or update the ERP. We stop at the decision on purpose.
    return {"status": "approved" if decision == "approve" else "rejected", "kind": row["kind"], "payload": as_json(row["payload"])}
