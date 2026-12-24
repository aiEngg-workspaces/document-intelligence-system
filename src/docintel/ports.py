"""The ports: what the core needs from the outside world.

Business code imports these and never a database driver or a cloud library. The working versions live in adapters/, and
container.py is the only file that knows which one is used. We move to the cloud one port at a time.

    port           laptop               cloud
    ObjectStore    a folder             S3                 this step
    JobQueue       a Postgres table     SQS                this step
    Ocr            Tesseract            LlamaParse         this step, also for charts
    Embedder       fastembed (free)     OpenAI
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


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
