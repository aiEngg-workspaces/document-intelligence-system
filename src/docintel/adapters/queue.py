"""JobQueue adapter: a Postgres table. It follows the same three rules as SQS and most other queues.

1. Receiving a job hides it for a while; it is not deleted.
2. If the worker finishes, it deletes the job. If the worker dies, the job shows up again.
3. So a job can run twice, and the pipeline must give the same result when it does.

Attempts are counted when a job is received, not when it fails, so a file that crashes the worker still
runs out of attempts.
"""

from __future__ import annotations

import time
import uuid

from ..db import Database
from ..ports import Job

HIDE_SECONDS = 120


class PostgresQueue:
    def __init__(self, db: Database):
        self.db = db

    def send(self, job: Job) -> None:
        with self.db.system() as tx:
            tx.all("insert into jobs (tenant_id, document_id) values (%(t)s, %(d)s::uuid)", t=job.tenant_id, d=job.document_id)

    def receive(self, wait_seconds: float = 0) -> Job | None:
        deadline = time.monotonic() + wait_seconds
        while True:
            with self.db.system() as tx:
                row = tx.one(
                    """
                    update jobs set receipt = %(r)s, attempt = attempt + 1, visible_at = now() + make_interval(secs => %(hide)s)
                    where id = (select id from jobs where visible_at <= now()
                                order by visible_at for update skip locked limit 1)
                    returning tenant_id, document_id, attempt, receipt
                    """,
                    r=uuid.uuid4().hex, hide=HIDE_SECONDS,
                )
            if row:
                return Job(**row)
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.3)

    def done(self, job: Job) -> None:
        with self.db.system() as tx:
            tx.all("delete from jobs where receipt = %(r)s", r=job.receipt)

    def retry(self, job: Job, delay_seconds: int) -> None:
        with self.db.system() as tx:
            tx.all("update jobs set receipt = '', visible_at = now() + make_interval(secs => %(d)s) where receipt = %(r)s",
                   d=delay_seconds, r=job.receipt)
