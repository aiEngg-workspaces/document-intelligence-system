"""The AWS adapters against a simulated AWS. Nothing here touches a real account."""

import hashlib
import json

import boto3
import pytest
from conftest import HALVERN, SAMPLES
from moto import mock_aws

from docintel import lambda_worker
from docintel.adapters.aws import S3Store, SqsQueue, job_from_message, load_secrets
from docintel.ports import Job

REGION = "us-east-1"


@pytest.fixture
def aws(monkeypatch):
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        monkeypatch.setenv(name, "testing")
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    with mock_aws():
        yield


def s3_event(key):
    return json.dumps({"Records": [{"s3": {"object": {"key": key}}}]})


def test_messages_from_s3_and_from_us_become_the_same_job():
    assert job_from_message(s3_event("halvern/abc/my+file%281%29.pdf"), 2) == Job("halvern", "abc", 2)
    assert job_from_message('{"tenant_id": "halvern", "document_id": "abc"}', 1) == Job("halvern", "abc", 1)
    assert job_from_message('{"Event": "s3:TestEvent"}', 1) is None


def test_the_upload_link_is_signed_for_one_file(aws):
    link = S3Store("files", REGION).upload_link("halvern/abc/x.pdf", "ab" * 32, 1234)
    signed = link.url.split("X-Amz-SignedHeaders=")[1].split("&")[0]
    assert "content-length" in signed and "x-amz-checksum-sha256" in signed + link.url.lower() and set(link.headers) == {"Content-Type", "x-amz-checksum-sha256"}


def test_sqs_hides_a_job_until_it_is_done(aws):
    url = boto3.client("sqs", region_name=REGION).create_queue(QueueName="jobs")["QueueUrl"]
    queue = SqsQueue(url, REGION)
    queue.send(Job("halvern", "abc"))
    job = queue.receive()
    assert (job.tenant_id, job.attempt) == ("halvern", 1) and queue.receive() is None
    queue.retry(job, 0)
    again = queue.receive()
    assert again.attempt == 2
    queue.done(again)
    assert queue.receive() is None


def test_secrets_are_loaded_into_the_environment(aws, monkeypatch):
    monkeypatch.setenv("ACCESS_CODE", "")
    boto3.client("ssm", region_name=REGION).put_parameter(Name="/docintel/ACCESS_CODE", Value="open-sesame", Type="SecureString")
    load_secrets("/docintel/", REGION)
    import os

    assert os.environ["ACCESS_CODE"] == "open-sesame"


def test_the_lambda_worker_processes_an_s3_event(app, monkeypatch):
    data = (SAMPLES / "halvern" / "invoice-OR-1190.pdf").read_bytes()
    doc = app.documents.start_upload(HALVERN, "bill.pdf", hashlib.sha256(data).hexdigest(), len(data))["document_id"]
    key = f"halvern/{doc}/bill.pdf"
    app.store.put(key, data)
    monkeypatch.setattr(lambda_worker, "get_app", lambda: app)
    record = {"messageId": "m1", "body": s3_event(key), "attributes": {"ApproximateReceiveCount": "1"}}
    assert lambda_worker.handler({"Records": [record]}, None) == {"batchItemFailures": []}
    assert app.documents.get(HALVERN, doc)["status"] == "ready"

    monkeypatch.setattr(app.store, "get", lambda k: (_ for _ in ()).throw(TimeoutError("slow")))
    app.documents.reprocess(HALVERN, doc)
    assert lambda_worker.handler({"Records": [record]}, None) == {"batchItemFailures": [{"itemIdentifier": "m1"}]}
