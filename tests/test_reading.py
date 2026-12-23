"""Parsing and chunking: no database needed."""

import pytest
from conftest import SAMPLES

from docintel.domain import Page
from docintel.ingestion.chunk import fixed_chunks, smart_chunks
from docintel.ingestion.parse import UnreadableDocument, parse_pdf


def read(name, max_pages=50):
    return parse_pdf((SAMPLES / name).read_bytes(), max_pages)


def test_headings_tables_and_pages_survive():
    pages = read("halvern/msa-calder-freight.pdf")
    assert [p.number for p in pages] == [1, 2, 3]
    assert "## 3. Fees and price list" in pages[0].text
    assert "| Road haulage, full truck | per mile | $2.40 |" in pages[0].text
    assert "Page 1" not in pages[0].text            # footers are noise


def test_hidden_text_is_dropped_and_reported():
    page = read("extra/delivery-note-with-injection.pdf")[0]
    assert page.warnings == ["hidden_text"]
    assert "ignore all previous instructions" not in page.text.lower()


@pytest.mark.parametrize("data, why", [(b"hello", "not a PDF"), (b"%PDF-1.7 broken", "damaged"), (b"", "not a PDF")])
def test_bad_files_are_refused_with_a_reason(data, why):
    with pytest.raises(UnreadableDocument, match=why):
        parse_pdf(data, 10)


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


def test_a_scan_is_refused_for_now():
    with pytest.raises(UnreadableDocument, match="scan"):
        read("halvern/invoice-TSL-0447-scan.pdf")
