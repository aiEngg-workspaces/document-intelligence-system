"""Parsing, understanding and chunking: no database needed."""

import pytest
from conftest import SAMPLES

from docintel.adapters.ocr import TesseractOcr
from docintel.domain import DocType, Page
from docintel.ingestion.chunk import fixed_chunks, smart_chunks
from docintel.ingestion.parse import UnreadableDocument, parse_pdf
from docintel.ingestion.understand import confidence, validate


def read(name, max_pages=50):
    return parse_pdf((SAMPLES / name).read_bytes(), TesseractOcr(), max_pages)


def test_headings_tables_and_pages_survive():
    pages = read("halvern/msa-calder-freight.pdf")
    assert [p.number for p in pages] == [1, 2, 3]
    assert "## 3. Fees and price list" in pages[0].text
    assert "| Road haulage, full truck | per mile | $2.40 |" in pages[0].text
    assert "Page 1" not in pages[0].text            # footers are noise


def test_a_scan_goes_through_ocr():
    page = read("halvern/invoice-TSL-0447-scan.pdf")[0]
    assert page.method == "ocr" and "TSL-0447" in page.text and "$7,606.00" in page.text


def test_hidden_text_is_dropped_and_reported():
    page = read("extra/delivery-note-with-injection.pdf")[0]
    assert page.warnings == ["hidden_text"]
    assert "ignore all previous instructions" not in page.text.lower()


@pytest.mark.parametrize("data, why", [(b"hello", "not a PDF"), (b"%PDF-1.7 broken", "damaged"), (b"", "not a PDF")])
def test_bad_files_are_refused_with_a_reason(data, why):
    with pytest.raises(UnreadableDocument, match=why):
        parse_pdf(data, TesseractOcr(), 10)


def test_page_limit():
    with pytest.raises(UnreadableDocument, match="over the limit"):
        read("halvern/h200-arm-manual.pdf", max_pages=2)


def test_smart_chunks_keep_tables_whole_and_never_cross_a_page():
    pages = read("halvern/h200-arm-manual.pdf")
    chunks = smart_chunks(pages, "H200 manual")
    table = next(c for c in chunks if "E-401" in c.text)
    assert "E-418" in table.text and table.page == 3 and table.section == "5. Error codes"
    assert all(c.context == "H200 manual" for c in chunks)
    halves = [c for c in fixed_chunks(pages) if "E-401" in c.text and "E-418" in c.text]
    assert not halves                                # the simple chunker does cut that table


def test_long_sections_are_split_with_overlap():
    text = "## Terms\n\n" + "\n\n".join(f"Clause {i} " + "word " * 60 for i in range(12))
    chunks = smart_chunks([Page(number=1, text=text)], "")
    assert len(chunks) > 2 and all(len(c.text) < 1500 for c in chunks) and {c.section for c in chunks} == {"Terms"}


# ---- confidence comes from the page, not from the model ----
PAGE = [Page(number=1, text="Invoice INV-7 dated 1 July 2026. Total due $12,500.00")]


@pytest.mark.parametrize("value, sure", [(12500.0, True), ("2026-07-01", True), ("INV-7", True), (12501.0, False), ("INV-9", False), (2500.0, False)])
def test_confidence_checks_that_the_value_is_printed(value, sure):
    assert (confidence({"x": value}, PAGE)["x"] == 1.0) is sure


def test_ocr_pages_are_trusted_a_little_less():
    assert confidence({"x": "INV-7"}, [PAGE[0].model_copy(update={"method": "ocr"})])["x"] == 0.9


def invoice(**changes):
    line = {"description": "Motor", "quantity": 2, "unit_price": 10.0, "amount": 20.0}
    return {"supplier": "A", "invoice_number": "1", "invoice_date": "2026-01-01", "due_date": "2026-02-01", "lines": [line],
            "surcharge": 0, "total": 20.0, **changes}


@pytest.mark.parametrize("changes, field", [
    ({"total": 25.0}, "total"), ({"due_date": "2025-12-01"}, "due_date"), ({"supplier": None}, "supplier"),
    ({"lines": [{"description": "Motor", "quantity": 2, "unit_price": 10.0, "amount": 30.0}], "total": 30.0}, "lines")])
def test_validation_finds_what_does_not_add_up(changes, field):
    assert [i.field for i in validate(DocType.INVOICE, invoice(**changes), {}, 0.8)] == [field]


def test_a_correct_invoice_has_no_issues():
    assert validate(DocType.INVOICE, invoice(), {}, 0.8) == []


def test_a_value_the_model_made_up_goes_to_a_person():
    issues = validate(DocType.INVOICE, invoice(), {"invoice_number": 0.3}, 0.8)
    assert "not printed in the document" in issues[0].message
