"""The AWS side of every port. The rest of the code does not know that this file exists."""

from __future__ import annotations

import base64
import json
from concurrent.futures import ThreadPoolExecutor

import boto3
from botocore.config import Config

from ..models.prices import cost_usd
from ..platform.tracing import add_usage
from ..ports import Job, UploadLink

RETRIES = Config(retries={"mode": "adaptive", "max_attempts": 5})


class S3Store:
    """The browser uploads straight to S3 with a link that works once, for one file, for five minutes."""

    def __init__(self, bucket: str, region: str):
        self.bucket = bucket
        self.s3 = boto3.client("s3", region_name=region, endpoint_url=f"https://s3.{region}.amazonaws.com",
                               config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))

    def upload_link(self, key: str, sha256: str, size: int) -> UploadLink:
        checksum = base64.b64encode(bytes.fromhex(sha256)).decode()
        url = self.s3.generate_presigned_url(
            "put_object", ExpiresIn=300,
            Params={"Bucket": self.bucket, "Key": key, "ContentType": "application/pdf", "ContentLength": size, "ChecksumSHA256": checksum})
        # Size and fingerprint are part of the signature, so S3 itself refuses a different file.
        return UploadLink(url, {"Content-Type": "application/pdf", "x-amz-checksum-sha256": checksum})

    def put(self, key: str, data: bytes) -> None:
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType="application/pdf")

    def get(self, key: str) -> bytes:
        return self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def delete(self, key: str) -> None:
        self.s3.delete_object(Bucket=self.bucket, Key=key)


class SqsQueue:
    def __init__(self, url: str, region: str):
        self.url, self.sqs = url, boto3.client("sqs", region_name=region)

    def send(self, job: Job) -> None:
        self.sqs.send_message(QueueUrl=self.url, MessageBody=json.dumps({"tenant_id": job.tenant_id, "document_id": job.document_id}))

    def receive(self, wait_seconds: float = 0) -> Job | None:
        out = self.sqs.receive_message(QueueUrl=self.url, MaxNumberOfMessages=1, WaitTimeSeconds=min(20, int(wait_seconds)),
                                       MessageSystemAttributeNames=["ApproximateReceiveCount"])
        for m in out.get("Messages", []):
            if job := job_from_message(m["Body"], int(m["Attributes"]["ApproximateReceiveCount"]), m["ReceiptHandle"]):
                return job
            self.sqs.delete_message(QueueUrl=self.url, ReceiptHandle=m["ReceiptHandle"])
        return None

    def done(self, job: Job) -> None:
        self.sqs.delete_message(QueueUrl=self.url, ReceiptHandle=job.receipt)

    def retry(self, job: Job, delay_seconds: int) -> None:
        self.sqs.change_message_visibility(QueueUrl=self.url, ReceiptHandle=job.receipt, VisibilityTimeout=delay_seconds)


def job_from_message(body: str, attempt: int, receipt: str = "") -> Job | None:
    """A message is either ours (process this again) or from S3 (a file arrived). The S3 key says which document it is."""
    from urllib.parse import unquote_plus

    data = json.loads(body)
    if "document_id" in data:
        return Job(data["tenant_id"], data["document_id"], attempt, receipt)
    for record in data.get("Records", []):
        tenant_id, document_id, _ = unquote_plus(record["s3"]["object"]["key"]).split("/", 2)
        return Job(tenant_id, document_id, attempt, receipt)
    return None                                          # S3 sends a test message when the event is set up


class TextractOcr:
    def __init__(self, region: str):
        self.textract = boto3.client("textract", region_name=region, config=RETRIES)

    def read(self, png: bytes) -> str:
        out = self.textract.detect_document_text(Document={"Bytes": png})
        lines = [b for b in out["Blocks"] if b["BlockType"] == "LINE"]
        rows: list[list[dict]] = []                      # put words on the same height back on the same line
        for line in sorted(lines, key=lambda b: b["Geometry"]["BoundingBox"]["Top"]):
            top = line["Geometry"]["BoundingBox"]["Top"]
            if rows and abs(rows[-1][0]["Geometry"]["BoundingBox"]["Top"] - top) < 0.008:
                rows[-1].append(line)
            else:
                rows.append([line])
        return "\n".join(" ".join(b["Text"] for b in sorted(r, key=lambda b: b["Geometry"]["BoundingBox"]["Left"])) for r in rows)


class BedrockEmbedder:
    """Titan Text Embeddings V2. One text per call, so documents are sent a few at a time in parallel."""

    def __init__(self, model: str, dim: int, region: str):
        self.name, self.model, self.dim = f"bedrock:{model}", model, dim
        self.bedrock = boto3.client("bedrock-runtime", region_name=region, config=RETRIES)

    def _one(self, text: str) -> tuple[list[float], int]:
        body = json.dumps({"inputText": text[:20_000], "dimensions": self.dim, "normalize": True})
        out = json.loads(self.bedrock.invoke_model(modelId=self.model, body=body)["body"].read())
        return out["embedding"], out["inputTextTokenCount"]

    def documents(self, texts: list[str]) -> list[list[float]]:
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(self._one, texts))
        self._count(sum(n for _, n in results))
        return [v for v, _ in results]

    def query(self, text: str) -> list[float]:
        vector, tokens = self._one(text)
        self._count(tokens)
        return vector

    def _count(self, tokens: int) -> None:
        add_usage(tokens, 0, cost_usd(self.model, tokens, 0))


def load_secrets(path: str, region: str) -> None:
    """Copy secrets from Parameter Store into the environment when the function starts."""
    import os

    for page in boto3.client("ssm", region_name=region).get_paginator("get_parameters_by_path").paginate(Path=path, WithDecryption=True):
        for p in page["Parameters"]:
            os.environ[p["Name"].removeprefix(path)] = p["Value"]


def database_token(host: str, port: int, user: str, region: str) -> str:
    """A password that lives for 15 minutes, made from the caller's IAM role. Nothing to store, nothing to leak."""
    return boto3.client("rds", region_name=region).generate_db_auth_token(DBHostname=host, Port=port, DBUsername=user)
