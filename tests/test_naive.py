from docintel.naive import SAMPLES, closest, cut, read


def test_it_reads_everything_except_the_scan():
    names = {p.document for p in read(SAMPLES)}
    assert "msa-calder-freight.pdf" in names and "invoice-TSL-0447-scan.pdf" not in names


def test_it_finds_an_error_code():
    assert any("E-417" in c.text for c in closest("What does error E-417 mean?", cut(read(SAMPLES))))


def test_chunks_overlap_and_cover_the_page():
    page = read(SAMPLES)[0]
    chunks = cut([page])
    assert chunks[0].text[-50:] == chunks[1].text[:50] and chunks[-1].text.endswith(page.text[-10:])
