"""The ports: what the core needs from the outside world.

Business code imports these and never a database driver or a cloud library. The working versions live in adapters/, and
container.py is the only file that knows which one is used. We move to the cloud one port at a time.

    port           laptop                  cloud
    ObjectStore    a folder                S3
    JobQueue       a Postgres table        SQS
    Ocr            Tesseract               Textract, or LlamaParse, also for charts
    Embedder       fastembed (free)        Bedrock or OpenAI
    Reranker       a small cross-encoder   a small language model

The database is not in this list: see db.py. Postgres on the laptop and Aurora on AWS speak the same language, so only its address changes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .domain import Hit


@dataclass
class UploadLink:
    url: str
    headers: dict[str, str]          # the browser must send exactly these


class ObjectStore(Protocol):
    def upload_link(self, key: str, sha256: str, size: int) -> UploadLink:
        """A short-lived link for one exact file. The browser uploads to it directly, so large files never pass through the API."""

    def put(self, key: str, data: bytes) -> None: ...
    def get(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...


@dataclass
class Job:
    tenant_id: str
    document_id: str
    attempt: int = 1
    receipt: str = ""       # proof that this worker holds the job; needed to acknowledge it


class JobQueue(Protocol):
    def send(self, job: Job) -> None: ...
    def receive(self, wait_seconds: float = 0) -> Job | None: ...
    def done(self, job: Job) -> None: ...
    def retry(self, job: Job, delay_seconds: int) -> None: ...


class Ocr(Protocol):
    def read(self, png: bytes) -> str: ...


class Embedder(Protocol):
    name: str
    dim: int

    def documents(self, texts: list[str]) -> list[list[float]]: ...
    def query(self, text: str) -> list[float]: ...


class Reranker(Protocol):
    def rank(self, query: str, hits: list[Hit]) -> list[Hit]:
        """Return the hits in a better order. score becomes relevance to the query, from 0 to 1."""
