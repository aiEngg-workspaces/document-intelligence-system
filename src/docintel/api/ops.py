"""What an operator needs: traces, spend, queue, quality scores and a health check."""

from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException

from ..db import as_json
from .deps import CurrentUser, Wired

router = APIRouter()


@router.get("/healthz")
def health() -> dict:
    """Alive. Does not touch the database, so a sleeping database never makes the app look dead."""
    return {"ok": True}


@router.get("/readyz")
def ready(app: Wired) -> dict:
    with app.db.system() as tx:
        tx.one("select 1 as ok")
    return {"ok": True}


@router.get("/api/traces")
def traces(app: Wired, user: CurrentUser) -> list[dict]:
    with app.db.tenant(user.tenant_id) as tx:
        return tx.all("select id, question, ms, cost_usd, created_at from traces order by created_at desc limit 30")


@router.get("/api/traces/{trace_id}")
def get_trace(trace_id: str, app: Wired, user: CurrentUser) -> dict:
    with app.db.tenant(user.tenant_id) as tx:
        row = tx.one("select question, body from traces where id = %(id)s", id=trace_id)
    if row is None:
        raise HTTPException(404, "Not found")
    return {"question": row["question"], **as_json(row["body"])}


@router.get("/api/ops")
def ops(app: Wired, user: CurrentUser) -> dict:
    s = app.settings
    with app.db.tenant(user.tenant_id) as tx:
        by_status = tx.all("select status, count(*) as n from documents group by status")
        speed = tx.one("select count(*) as questions, coalesce(percentile_cont(0.5) within group (order by ms), 0) as p50, "
                       "coalesce(percentile_cont(0.95) within group (order by ms), 0) as p95, coalesce(sum(cost_usd), 0) as usd "
                       "from traces where created_at > now() - interval '24 hours'")
    return {"documents": {r["status"]: r["n"] for r in by_status}, "last_24_hours": speed,
            "budget": {"spent": app.budget.spent_today(), "limit": s.daily_budget_usd},
            "setup": {"model": s.model, "small_model": s.small_model or s.model, "embeddings": app.retriever.embedder.name,
                      "reranker": s.reranker, "storage": s.storage, "queue": s.queue, "ocr": s.ocr}}


@router.get("/api/evals")
def evals(app: Wired, user: CurrentUser) -> list[dict]:
    """The saved scoreboards, newest first."""
    reports = [json.loads(f.read_text()) for f in (app.settings.data_dir / "evals").glob("results-*.json")]
    return sorted(reports, key=lambda r: r["at"], reverse=True)
