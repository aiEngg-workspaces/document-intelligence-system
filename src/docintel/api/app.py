"""The web app: routes on top, one page for the browser, and errors turned into clear answers."""

from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg.errors import InvalidTextRepresentation
from pydantic import BaseModel

from ..container import get_app
from ..domain import User
from ..ingestion.service import NotFound
from ..platform.guard import make_token
from . import ask, documents, review
from .deps import Wired

STATIC = Path(__file__).parent.parent / "static"
PAGES = ["Ask", "Library", "Review"]          # the tabs this version of the app has
TENANTS = {"halvern": "Halvern Robotics", "osterly": "Osterly Foods", "halvern-full": "Halvern Robotics, full library",
           "real": "Real contracts (public filings)"}


@asynccontextmanager
async def lifespan(_: FastAPI):
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    threading.Thread(target=get_app().worker.run_forever, daemon=True).start()     # one command starts everything
    yield


app = FastAPI(title="Document Intelligence System", lifespan=lifespan)
for module in (documents, ask, review):
    app.include_router(module.router)


class SignIn(BaseModel):
    tenant: str
    name: str = "demo"
    role: str = "reviewer"
    code: str = ""


@app.post("/api/sign-in")
def sign_in(body: SignIn, wired: Wired) -> dict:
    """A demo sign-in: pick a company. The access code keeps strangers out when the app is on the internet."""
    s = wired.settings
    if s.access_code and body.code != s.access_code:
        raise HTTPException(401, "Wrong access code")
    if body.tenant not in TENANTS or body.role not in ("analyst", "reviewer"):
        raise HTTPException(422, "Unknown company or role")
    user = User(id=body.name[:40] or "demo", tenant_id=body.tenant, role=body.role)
    return {"token": make_token(user, s.auth_secret), "user": user.model_dump(), "company": TENANTS[body.tenant]}


@app.get("/api/start")
def start(wired: Wired) -> dict:
    return {"companies": TENANTS, "needs_code": bool(wired.settings.access_code), "pages": PAGES}


@app.exception_handler(NotFound)
@app.exception_handler(InvalidTextRepresentation)          # an id that is not a UUID
def not_found(_, __) -> JSONResponse:
    return JSONResponse({"detail": "Not found"}, 404)


@app.exception_handler(ValueError)
def bad_request(_, e: ValueError) -> JSONResponse:
    return JSONResponse({"detail": str(e)}, 422)


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
