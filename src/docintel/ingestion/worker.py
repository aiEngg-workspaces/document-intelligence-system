"""The worker: take a job, run the pipeline, and decide what a failure means.

Two kinds of failure need two different answers:
  the file is bad        a locked or empty PDF. Trying again cannot help, so fail now and say why.
  the world is bad       a timeout or a busy model. Wait and try again, a little longer each time.
After max_attempts we stop, mark the document as failed and keep the reason. On AWS the message also lands in the
dead-letter queue, which raises an alarm, because a problem that survives three attempts needs a person.
"""

from __future__ import annotations

import logging
import time

from ..config import Settings
from ..db import Database
from ..platform.tracing import trace
from ..ports import Job, JobQueue
from .parse import UnreadableDocument
from .pipeline import Pipeline
from .service import DocumentService

log = logging.getLogger("docintel.worker")


class Worker:
    def __init__(self, db: Database, queue: JobQueue, pipeline: Pipeline, documents: DocumentService, settings: Settings):
        self.db, self.queue, self.pipeline, self.documents, self.settings = db, queue, pipeline, documents, settings

    def handle(self, job: Job) -> str:
        """Returns done, failed (a bad file), retry, or gave_up (no attempts left)."""
        with trace(f"ingest:{job.document_id}", company=job.tenant_id):
            if job.attempt > self.settings.max_attempts:         # every earlier attempt killed the worker, so nobody could say "failed"
                self._fail(job, f"Gave up after {self.settings.max_attempts} attempts: the worker stopped each time")
                return "gave_up"
            try:
                self.documents.mark_arrived(job.tenant_id, job.document_id)    # S3 puts files on the queue without telling us first
                self.pipeline.run(job.tenant_id, job.document_id)
                return "done"
            except UnreadableDocument as e:
                self._fail(job, str(e))
                return "failed"
            except Exception as e:  # noqa: BLE001 - whatever went wrong, the job must end in a known state
                log.exception("Attempt %s failed for %s", job.attempt, job.document_id)
                if job.attempt >= self.settings.max_attempts:
                    self._fail(job, f"Gave up after {job.attempt} attempts: {type(e).__name__}: {e}")
                    return "gave_up"
                return "retry"

    def run_once(self, wait_seconds: float = 0) -> str | None:
        job = self.queue.receive(wait_seconds)
        if job is None:
            return None
        result = self.handle(job)
        if result == "retry":
            self.queue.retry(job, delay_seconds=5 * 2 ** (job.attempt - 1))    # 5 s, 10 s, 20 s
        else:
            self.queue.done(job)
        return result

    def run_forever(self) -> None:
        log.info("Worker ready")
        while True:
            try:
                self.run_once(wait_seconds=10)
            except Exception:  # noqa: BLE001 - the database or the network was away for a moment. The job is hidden, not lost
                log.exception("The worker could not take a job. Trying again in 5 seconds")
                time.sleep(5)

    def _fail(self, job: Job, reason: str) -> None:
        with self.db.tenant(job.tenant_id) as tx:
            tx.all("update documents set status = 'failed', error = %(e)s, updated_at = now() where id = %(id)s::uuid",
                   e=reason[:500], id=job.document_id)
