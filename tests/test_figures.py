"""Pictures inside a page: found, read, and never skipped in silence. No test calls a paid service."""

import httpx
import pytest
from conftest import HALVERN, SAMPLES, add, drain

from docintel.adapters.vision import LlamaParseReader, ModelReader
from docintel.ingestion.parse import parse_pdf

REPORT = SAMPLES / "extra" / "service-report-calder-q3-2026.pdf"
TABLE = "# On time\n\n| Month | On time |\n| --- | --- |\n| September 2026 | 94.2% |"


class Reader:
    def __init__(self, answer):
        self.answer, self.seen = answer, []

    def read(self, png: bytes) -> str:
        self.seen.append(png)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def test_only_the_picture_is_sent_and_its_numbers_join_the_page():
    reader = Reader(TABLE)
    page = parse_pdf(REPORT.read_bytes(), Reader(""), 10, figures=reader)[0]
    assert len(reader.seen) == 1 and reader.seen[0].startswith(b"\x89PNG")
    assert page.method == "text+figure" and page.warnings == []
    assert "driver shortage" in page.text and "| September 2026 | 94.2% |" in page.text
    before, after = page.text.split("Figure, read from a picture")
    assert before.rstrip().endswith("Master Services Agreement.") and "## 2. Comments" in after       # in its place, in its section
    assert "# On time" not in page.text                                                              # its title is not a new section


@pytest.mark.parametrize("reader", [None, Reader(""), Reader(TimeoutError("slow"))])
def test_a_picture_nobody_could_read_is_reported_and_the_text_is_kept(reader):
    page = parse_pdf(REPORT.read_bytes(), Reader(""), 10, figures=reader)[0]
    assert page.warnings == ["picture_not_read"] and "driver shortage" in page.text and page.method == "text"


def test_pages_without_a_picture_cost_nothing():
    reader = Reader(TABLE)
    for name in ("msa-calder-freight", "h200-arm-manual", "invoice-TSL-0447-scan"):
        parse_pdf((SAMPLES / "halvern" / f"{name}.pdf").read_bytes(), Reader("a scanned page with enough text on it to be useful"), 10, figures=reader)
    assert reader.seen == []


def test_a_person_sees_the_report_until_somebody_can_read_the_chart(app):
    doc = add(app, HALVERN, "extra/service-report-calder-q3-2026.pdf")
    drain(app)
    found = app.documents.get(HALVERN, doc)
    assert found["status"] == "needs_review" and "picture on page 1" in found["extraction"]["issues"][0]["message"]

    app.worker.pipeline.figures = Reader(TABLE)
    app.documents.reprocess(HALVERN, doc)
    drain(app)
    found = app.documents.get(HALVERN, doc)
    assert found["status"] == "ready"
    chart = next(c for c in found["chunks"] if "94.2%" in c["text"])
    assert chart["section"] == "1. Deliveries on time" and "The chart shows" in chart["text"]          # whoever finds the text finds the numbers


def test_the_offline_model_admits_that_it_cannot_see(app):
    page = parse_pdf(REPORT.read_bytes(), Reader(""), 10, figures=ModelReader(app.worker.pipeline.llm))[0]
    assert page.warnings == ["picture_not_read"] and page.method == "text"


def test_the_model_gets_the_picture(app):
    calls = []

    class Eyes(type(app.worker.pipeline.llm.main)):
        def text(self, task, system, user, max_tokens, image=None):
            calls.append((task, image))
            return super().text(task, system, user, max_tokens)

    app.worker.pipeline.llm.main = Eyes()
    ModelReader(app.worker.pipeline.llm).read(b"png")
    assert calls == [("figure", b"png")]


def llamaparse(monkeypatch, status: int, body: dict, **options) -> LlamaParseReader:
    """The real client of LlamaParse, talking to a pretend server."""
    from llama_cloud import LlamaCloud

    monkeypatch.setenv("LLAMA_CLOUD_API_KEY", "llx-test")
    reader = LlamaParseReader(**options)
    reader.requests = []

    def answer(request: httpx.Request) -> httpx.Response:
        reader.requests.append(request)
        return httpx.Response(status, json=body)

    reader.client = LlamaCloud(http_client=httpx.Client(transport=httpx.MockTransport(answer)), max_retries=0)
    return reader


JOB = {"id": "j1", "project_id": "p1", "status": "COMPLETED", "tier": "agentic", "version": "latest"}


def test_llamaparse_answers_in_markdown(monkeypatch):
    done = {"job": JOB, "markdown": {"pages": [{"page_number": 1, "markdown": TABLE, "success": True}]}}
    reader = llamaparse(monkeypatch, 200, {**JOB, **done})
    assert "| September 2026 | 94.2% |" in reader.read(b"png")
    sent = reader.requests[0].content
    assert "/parse" in str(reader.requests[0].url) and b"cost_effective" in sent and b"output_tables_as_markdown" in sent


def test_when_the_free_credits_are_used_up(monkeypatch):
    empty = {"detail": "You've exceeded the maximum number of credits for your plan."}
    assert llamaparse(monkeypatch, 402, empty, instead=Reader("the local reader")).read(b"png") == "the local reader"      # a scan: OCR can do it
    reader = llamaparse(monkeypatch, 402, empty)                                                                            # a chart: say so
    page = parse_pdf(REPORT.read_bytes(), Reader(""), 10, figures=reader)[0]
    assert page.warnings == ["picture_not_read"] and len(reader.requests) == 1
