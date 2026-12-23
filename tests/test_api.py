"""The app through its front door, the way the browser uses it."""

import hashlib
import json

import pytest
from conftest import SAMPLES, drain
from fastapi.testclient import TestClient

from docintel.api.app import app as web
from docintel.container import get_app


@pytest.fixture
def client(library):
    web.dependency_overrides[get_app] = lambda: library
    yield TestClient(web)                    # without "with", so the background worker does not start
    web.dependency_overrides.clear()


def sign_in(client, tenant="halvern", role="reviewer"):
    token = client.post("/api/sign-in", json={"tenant": tenant, "role": role}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def events(response):
    out = []
    for block in response.text.strip().split("\n\n"):
        kind, data = block.split("\n", 1)
        out.append((kind.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return out


def test_everything_needs_a_sign_in(client):
    for path in ("/api/documents", "/api/reviews", "/api/ops", "/api/traces", "/api/evals"):
        assert client.get(path).status_code == 401


def test_upload_through_the_signed_link(client, library):
    me, data = sign_in(client, "osterly"), (SAMPLES / "halvern" / "invoice-OR-1190.pdf").read_bytes()
    body = {"name": "bill.pdf", "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
    up = client.post("/api/documents", json=body, headers=me).json()
    link = up["upload"]["url"]
    assert client.put(link.replace("signature=", "signature=0"), content=data).status_code == 403
    assert client.put(link, content=data + b"x").status_code == 403          # the link is for one exact file
    assert client.put(link, content=data).status_code == 200
    assert drain(library) == ["done"]
    assert client.get(f"/api/documents/{up['document_id']}", headers=me).json()["status"] == "ready"
    assert client.post("/api/documents", json=body, headers=me).json()["duplicate"]


def test_another_companys_document_looks_like_it_does_not_exist(client):
    mine = client.get("/api/documents", headers=sign_in(client)).json()[0]["id"]
    other = sign_in(client, "osterly")
    for call in (client.get(f"/api/documents/{mine}", headers=other), client.get(f"/api/documents/{mine}/file", headers=other),
                 client.delete(f"/api/documents/{mine}", headers=other), client.get("/api/documents/not-an-id", headers=other)):
        assert call.status_code == 404


def test_the_answer_streams_and_leaves_a_trace(client):
    me = sign_in(client)
    got = events(client.post("/api/ask", json={"question": "What does error E-417 mean?", "strategy": "advanced"}, headers=me))
    kinds = [k for k, _ in got]
    assert kinds.count("token") > 3 and kinds[-1] == "answer"
    answer = got[-1][1]
    assert "Brake" in answer["text"] and answer["citations"][0]["page"] == 3
    spans = [s["name"] for s in client.get(f"/api/traces/{answer['trace_id']}", headers=me).json()["spans"]]
    assert "retrieve:advanced" in spans and "model:answer" in spans


def test_a_person_corrects_a_field(client):
    me = sign_in(client)
    doc = client.get("/api/reviews", headers=me).json()["documents"][0]
    assert client.post(f"/api/reviews/{doc['id']}", json={"changes": {"nope": 1}}, headers=me).status_code == 422
    assert client.post(f"/api/reviews/{doc['id']}", json={"changes": {"total": 5196.0}}, headers=me).status_code == 200
    after = client.get(f"/api/documents/{doc['id']}", headers=me).json()
    assert after["status"] == "ready" and after["extraction"]["data"]["total"] == 5196.0 and after["extraction"]["reviewed_by"] == "demo"


def test_only_a_reviewer_can_approve_and_only_once(client):
    boss, analyst = sign_in(client), sign_in(client, role="analyst")
    events(client.post("/api/ask", json={"question": "Dispute invoice INV-2098 if it is overcharged"}, headers=analyst))
    action = client.get("/api/reviews", headers=boss).json()["actions"][0]["id"]
    url = f"/api/approvals/{action}/approve"
    assert [client.post(url, headers=analyst).status_code, client.post(url, headers=boss).status_code, client.post(url, headers=boss).status_code] == [403, 200, 409]


def test_bad_input_gets_a_clear_answer(client):
    me = sign_in(client)
    assert client.post("/api/ask", json={"question": "hi there", "strategy": "magic"}, headers=me).status_code == 422
    assert client.post("/api/ask", json={"question": " "}, headers=me).status_code == 422


def test_the_access_code_protects_a_public_link(client, library, monkeypatch):
    monkeypatch.setattr(library.settings, "access_code", "open-sesame")
    assert client.post("/api/sign-in", json={"tenant": "halvern"}).status_code == 401
    assert client.post("/api/sign-in", json={"tenant": "halvern", "code": "open-sesame"}).status_code == 200


def test_health(client):
    assert client.get("/healthz").json() == {"ok": True} == client.get("/readyz").json()
