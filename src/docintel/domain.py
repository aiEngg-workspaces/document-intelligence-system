"""The words of the business: documents, pages, chunks, answers. No database, no cloud, no model here."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class Status(StrEnum):
    UPLOADING = "uploading"        # we gave out an upload link, the file has not arrived yet
    QUEUED = "queued"
    PARSING = "parsing"
    UNDERSTANDING = "understanding"
    INDEXING = "indexing"
    READY = "ready"
    NEEDS_REVIEW = "needs_review"  # searchable, but a person must check the extracted fields
    FAILED = "failed"


# The state machine. A document can only move along these arrows.
NEXT: dict[Status, set[Status]] = {
    Status.UPLOADING: {Status.QUEUED},
    Status.QUEUED: {Status.PARSING, Status.FAILED},
    Status.PARSING: {Status.UNDERSTANDING, Status.INDEXING, Status.QUEUED, Status.FAILED},   # "understanding" arrives in step 3
    Status.UNDERSTANDING: {Status.INDEXING, Status.QUEUED, Status.FAILED},
    Status.INDEXING: {Status.READY, Status.NEEDS_REVIEW, Status.QUEUED, Status.FAILED},
    Status.READY: {Status.QUEUED, Status.PARSING},                      # re-index
    Status.NEEDS_REVIEW: {Status.READY, Status.QUEUED, Status.PARSING},  # approved, or re-index
    Status.FAILED: {Status.QUEUED},                                     # retry by hand
}


class DocType(StrEnum):
    INVOICE = "invoice"
    CONTRACT = "contract"
    AMENDMENT = "amendment"
    POLICY = "policy"
    MANUAL = "manual"
    OTHER = "other"


class User(BaseModel):
    id: str
    tenant_id: str
    role: str = "analyst"          # analyst | reviewer


class Page(BaseModel):
    number: int
    text: str                      # headings start with "## ", tables are Markdown
    method: str = "text"           # text | ocr
    warnings: list[str] = []


class Chunk(BaseModel):
    ordinal: int
    page: int
    section: str = ""
    text: str
    context: str = ""              # who and what this chunk is about, added before indexing
    chunker: str = "smart"         # fixed | smart

    @property
    def indexed_text(self) -> str:
        return f"{self.context}\n{self.text}" if self.context else self.text


class Hit(BaseModel):
    """A chunk that a search returned."""

    chunk_id: int
    document_id: str
    document: str
    doc_type: str = "other"
    page: int
    section: str = ""
    text: str
    context: str = ""
    score: float = 0.0
    found_by: list[str] = []       # vector, keyword, link: useful when you debug a bad answer


class Issue(BaseModel):
    field: str
    severity: str = "error"        # error | warning
    message: str


class Citation(BaseModel):
    number: int
    document_id: str
    document: str
    page: int
    section: str = ""
    quote: str = ""


class Answer(BaseModel):
    text: str
    citations: list[Citation] = []
    abstained: bool = False
    grounded: bool = True          # every number in the answer appears in a cited source
    warnings: list[str] = []
    strategy: str = ""
    route: str = "lookup"          # lookup | analysis
    cached: bool = False
    trace_id: str = ""
    cost_usd: float = 0.0
    latency_ms: int = 0
    steps: list[dict] = Field(default_factory=list)   # what the agent did, in order
    approval: dict | None = None                      # an action waiting for a person
