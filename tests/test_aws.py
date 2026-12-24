"""The AWS adapters against a simulated AWS. Nothing here touches a real account."""

import hashlib
import json

import boto3
import pytest
from conftest import HALVERN, SAMPLES, add, drain
from moto import mock_aws

from docintel import lambda_worker
from docintel.adapters.aws import S3Store, SqsQueue, job_from_message, load_secrets
from docintel.container import make_storage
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


def test_s3_without_sqs_is_refused(app):
    with pytest.raises(ValueError, match="needs QUEUE=sqs"):
        make_storage(app.settings.model_copy(update={"storage": "s3"}), app.db)


def test_loading_into_s3_does_not_queue_the_file_twice(app, aws, monkeypatch):
    boto3.client("s3", region_name=REGION).create_bucket(Bucket="files")
    app.documents.store, sent = S3Store("files", REGION), []
    monkeypatch.setattr(app, "store", app.documents.store)
    monkeypatch.setattr(app, "settings", app.settings.model_copy(update={"storage": "s3"}))
    monkeypatch.setattr(app.queue, "send", sent.append)
    add(app, HALVERN, "halvern/invoice-OR-1190.pdf")
    assert sent == []                                                        # S3 announces it, so we must not


def test_files_and_queue_on_aws_everything_else_on_the_laptop(app, aws):
    """The first step into the cloud. Nobody tells the app that the file arrived: S3 tells the queue, and the worker finds out."""
    boto3.client("s3", region_name=REGION).create_bucket(Bucket="files")
    sqs = boto3.client("sqs", region_name=REGION)
    url = sqs.create_queue(QueueName="jobs")["QueueUrl"]
    store, queue = S3Store("files", REGION), SqsQueue(url, REGION)
    app.documents.store = app.worker.pipeline.store = store
    app.documents.queue = app.worker.queue = queue

    data = (SAMPLES / "halvern" / "invoice-OR-1190.pdf").read_bytes()
    up = app.documents.start_upload(HALVERN, "bill.pdf", hashlib.sha256(data).hexdigest(), len(data))
    assert "files.s3.us-east-1.amazonaws.com" in up["upload"]["url"]
    key = f"halvern/{up['document_id']}/bill.pdf"
    store.put(key, data)                                                     # the browser does this with the signed link
    assert app.documents.get(HALVERN, up["document_id"])["status"] == "uploading"
    sqs.send_message(QueueUrl=url, MessageBody=s3_event(key))                # and S3 does this
    assert drain(app) == ["done"]
    assert app.documents.get(HALVERN, up["document_id"])["status"] == "ready"
