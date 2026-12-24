"""The pipeline against a real database: happy path, repeats, failures and clean-up."""

import hashlib

import pytest
from conftest import HALVERN, SAMPLES, add, drain

from docintel.ingestion.service import NotFound


def status(app, document_id):
    return app.documents.get(HALVERN, document_id)["status"]


def count_chunks(app, document_id):
    return len(app.documents.get(HALVERN, document_id)["chunks"])


def test_upload_to_ready(app):
    doc = add(app, HALVERN, "halvern/invoice-INV-2098.pdf")
    assert status(app, doc) == "queued"
    assert drain(app) == ["done"]
    found = app.documents.get(HALVERN, doc)
    assert found["status"] == "ready" and found["extraction"]["data"]["total"] == 7646.40


def test_a_wrong_total_waits_for_a_person(app):
    doc = add(app, HALVERN, "halvern/invoice-BW-88342.pdf")
    drain(app)
    found = app.documents.get(HALVERN, doc)
    assert found["status"] == "needs_review"
    assert "5,196.00" in found["extraction"]["issues"][0]["message"]


def test_processing_twice_changes_nothing(app):
    doc = add(app, HALVERN, "halvern/msa-calder-freight.pdf")
    drain(app)
    before = count_chunks(app, doc)
    app.documents.reprocess(HALVERN, doc)
    drain(app)
    assert count_chunks(app, doc) == before > 0


def test_the_same_file_twice_is_one_document(app):
    first = add(app, HALVERN, "halvern/invoice-OR-1190.pdf")
    second = add(app, HALVERN, "halvern/invoice-OR-1190.pdf")
    assert first == second and drain(app) == ["done"] and len(app.documents.list(HALVERN)) == 1


def put_bytes(app, data: bytes) -> str:
    up = app.documents.start_upload(HALVERN, "x.pdf", hashlib.sha256(data).hexdigest(), len(data))
    app.store.put(f"halvern/{up['document_id']}/x.pdf", data)
    app.documents.uploaded("halvern", up["document_id"])
    return up["document_id"]


def test_a_broken_file_fails_at_once_and_says_why(app):
    doc = put_bytes(app, b"%PDF-1.4 nonsense")
    assert drain(app) == ["failed"]                      # one attempt: trying again cannot fix the file
    assert "damaged" in app.documents.get(HALVERN, doc)["error"]


def test_a_temporary_problem_is_retried_and_then_works(app, monkeypatch):
    doc = add(app, HALVERN, "halvern/invoice-OR-1190.pdf")
    real, calls = app.store.get, []

    def flaky(key):
        calls.append(key)
        if len(calls) == 1:
            raise TimeoutError("storage is slow")
        return real(key)

    monkeypatch.setattr(app.store, "get", flaky)
    monkeypatch.setattr(app.queue, "retry", lambda job, delay_seconds: type(app.queue).retry(app.queue, job, 0))
    assert drain(app) == ["retry", "done"] and status(app, doc) == "ready"


def test_it_gives_up_after_the_last_attempt(app, monkeypatch):
    doc = add(app, HALVERN, "halvern/invoice-OR-1190.pdf")
    monkeypatch.setattr(app.store, "get", lambda key: (_ for _ in ()).throw(TimeoutError("still slow")))
    monkeypatch.setattr(app.queue, "retry", lambda job, delay_seconds: type(app.queue).retry(app.queue, job, 0))
    assert drain(app) == ["retry", "retry", "gave_up"]
    assert "Gave up after 3 attempts" in app.documents.get(HALVERN, doc)["error"]


def test_a_file_that_crashes_the_worker_runs_out_of_attempts(app, monkeypatch):
    """A crash is not an exception we can catch: the worker is gone. Only the count, taken at pick-up, can stop the next one."""
    monkeypatch.setattr("docintel.adapters.queue.HIDE_SECONDS", 0)       # the job of a dead worker shows up again at once
    real, started, crashes = app.worker.pipeline.run, [], 2

    def run(tenant_id, document_id):
        started.append(document_id)
        if len(started) <= crashes:
            raise SystemExit("out of memory")
        return real(tenant_id, document_id)

    monkeypatch.setattr(app.worker.pipeline, "run", run)

    def crash_and_restart(times):
        for _ in range(times):
            with pytest.raises(SystemExit):
                app.worker.run_once()

    doc = add(app, HALVERN, "halvern/invoice-OR-1190.pdf")
    crash_and_restart(2)
    assert drain(app) == ["done"] and status(app, doc) == "ready"        # the third attempt still counts

    started.clear()
    crashes = 3
    app.documents.reprocess(HALVERN, doc)
    crash_and_restart(3)
    assert drain(app) == ["gave_up"] and len(started) == 3               # the fourth never starts
    assert "Gave up after 3 attempts" in app.documents.get(HALVERN, doc)["error"]


def test_a_job_that_is_being_worked_on_is_hidden(app):
    add(app, HALVERN, "halvern/invoice-OR-1190.pdf")
    assert app.queue.receive() is not None
    assert app.queue.receive() is None                   # a second worker sees nothing


def test_delete_removes_everything(app):
    doc = add(app, HALVERN, "halvern/invoice-OR-1190.pdf")
    drain(app)
    app.documents.delete(HALVERN, doc)
    with pytest.raises(NotFound):
        app.documents.get(HALVERN, doc)
    with app.db.tenant("halvern") as tx:
        assert tx.one("select count(*) as n from chunks")["n"] == 0
    assert not list(app.store.folder.rglob("*.pdf"))


@pytest.mark.parametrize("name, sha, size", [("a.exe", "0" * 64, 10), ("a.pdf", "short", 10), ("a.pdf", "0" * 64, 0), ("a.pdf", "0" * 64, 10**9)])
def test_uploads_are_checked_before_a_link_is_given(app, name, sha, size):
    with pytest.raises(ValueError):
        app.documents.start_upload(HALVERN, name, sha, size)


def test_links_work_whichever_file_comes_first(app):
    amendment = add(app, HALVERN, "halvern/amendment-1-calder-freight.pdf")
    drain(app)
    contract = add(app, HALVERN, "halvern/msa-calder-freight.pdf")
    drain(app)
    assert [(x["kind"], x["direction"]) for x in app.documents.get(HALVERN, contract)["links"]] == [("amends", "in")]
    assert app.documents.get(HALVERN, amendment)["links"][0]["id"] == contract


def test_a_new_policy_retires_the_old_one(app):
    for year in (2026, 2025):
        add(app, HALVERN, f"halvern/travel-policy-{year}.pdf")
    drain(app)
    assert {d["name"]: d["current"] for d in app.documents.list(HALVERN)} == {"travel-policy-2025.pdf": False, "travel-policy-2026.pdf": True}


def test_samples_exist():
    assert len(list(SAMPLES.rglob("*.pdf"))) >= 17
