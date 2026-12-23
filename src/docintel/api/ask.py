"""Ask a question. The answer streams back as server-sent events while it is being written."""

from __future__ import annotations

import json
import queue
import threading
from collections.abc import Iterator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from ..answering.checks import BadQuestion, check_question
from ..domain import User
from ..models.gateway import ModelUnavailable
from ..platform.guard import BudgetSpent, TooFast
from ..retrieval.strategies import STRATEGIES
from .deps import CurrentUser, Wired

router = APIRouter()


class Question(BaseModel):
    question: str
    strategy: str = "auto"
    use_cache: bool = True


@router.get("/api/strategies")
def strategies() -> list[str]:
    return ["auto", *STRATEGIES]


@router.post("/api/ask")
def ask(body: Question, app: Wired, user: CurrentUser) -> StreamingResponse:
    if body.strategy not in ("auto", "agent", *STRATEGIES):
        raise HTTPException(422, "Unknown strategy")
    try:
        check_question(body.question)
    except BadQuestion as e:
        raise HTTPException(422, str(e)) from e
    app.limiter.spend(f"{user.tenant_id}:{user.id}")
    return StreamingResponse(_events(app, user, body), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _events(app, user: User, body: Question) -> Iterator[str]:
    """The answer is produced in one thread and sent from another, with a queue in between."""
    out: queue.Queue = queue.Queue()

    def work() -> None:
        try:
            answer = app.assistant.ask(user, body.question, body.strategy, body.use_cache,
                                       on_token=lambda t: out.put(("token", t)), on_step=lambda s: out.put(("step", s)))
            out.put(("answer", answer.model_dump()))
        except (BudgetSpent, ModelUnavailable, TooFast) as e:
            out.put(("error", str(e)))
        except Exception:  # noqa: BLE001 - details go to the log, never to the browser
            import logging
            logging.getLogger("docintel").exception("Question failed")
            out.put(("error", "Something went wrong. Please try again."))
        out.put(None)

    threading.Thread(target=work, daemon=True).start()
    while (item := out.get()) is not None:
        kind, data = item
        yield f"event: {kind}\ndata: {json.dumps(data)}\n\n"
