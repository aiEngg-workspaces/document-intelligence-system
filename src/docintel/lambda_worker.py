"""The worker on AWS Lambda. SQS calls it with one message; the pipeline is the same one the laptop runs."""

from __future__ import annotations

import logging

from .adapters.aws import job_from_message
from .container import get_app

logging.getLogger().setLevel(logging.INFO)


def handler(event: dict, _context) -> dict:
    app, again = get_app(), []
    for record in event["Records"]:
        job = job_from_message(record["body"], int(record["attributes"]["ApproximateReceiveCount"]))
        if job is None:
            continue
        app.documents.mark_arrived(job.tenant_id, job.document_id)       # true the first time, harmless after that
        if app.worker.handle(job) in ("retry", "gave_up"):
            # SQS shows the message again after its visibility timeout, or moves it to the dead-letter queue after the last attempt.
            again.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": again}
