"""Stage 1, parse: turn a PDF into clean text, page by page.

Text layer first, because it is exact and free. OCR only for pages that have no text. A page can also have both: text, and a
chart with the numbers that matter. Nobody notices when a chart is skipped, so we look for pictures and say when we could not read one.
We keep three things that plain text extraction throws away, because retrieval needs them later:
page numbers (for citations), headings (for sections) and tables (as Markdown rows).
"""

from __future__ import annotations

import io
import logging
import re
import statistics
import threading
from collections import Counter
from collections.abc import Callable

import pdfplumber
import pypdfium2 as pdfium
from PIL import Image

from ..domain import Page
from ..ports import Ocr

MIN_TEXT = 40            # fewer characters than this means the page is a picture
PDFIUM = threading.Lock()   # the PDF renderer is not thread-safe, so one page is drawn at a time
FOOTER_AT = 0.94         # ignore the bottom 6% of the page: page numbers and "Confidential"
FIGURE = (0.08, 0.9)     # share of the page. Smaller is a logo; larger is a scan with the text already behind it

log = logging.getLogger("docintel.parse")


class UnreadableDocument(ValueError):
    """The file can never be processed. Retrying will not help."""


def _is_hidden(char: dict) -> bool:
    """Text a person cannot see: tiny, or almost white. A favourite place to hide orders for an AI."""
    colour = char.get("non_stroking_color")
    shades = colour if isinstance(colour, tuple | list) else (colour,)
    near_white = len(shades) in (1, 3) and all(isinstance(c, int | float) and c > 0.9 for c in shades)
    return near_white or char["size"] < 4


def _markdown(rows: list[list[str | None]]) -> str:
    cells = [[" ".join((c or "").split()) for c in row] for row in rows]
    head, *rest = cells
    return "\n".join(["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)] + ["| " + " | ".join(r) + " |" for r in rest])


def _body_size(pdf) -> float:
    """The most common letter size in the whole document. Anything clearly larger is a heading."""
    sizes = Counter(round(c["size"], 1) for page in pdf.pages for c in page.chars if not _is_hidden(c))
    return sizes.most_common(1)[0][0] if sizes else 10.0


def _read_text_page(page, body: float, figures: list[tuple[float, str]] = ()) -> tuple[str, list[str]]:
    visible = page.filter(lambda o: o["object_type"] != "char" or not _is_hidden(o))
    warnings = ["hidden_text"] if len(visible.chars) < len(page.chars) else []   # we drop it, and we tell people

    tables = visible.find_tables()
    lines = [
        line for line in visible.extract_text_lines(return_chars=True)
        if (middle := (line["top"] + line["bottom"]) / 2) <= page.height * FOOTER_AT
        and not any(t.bbox[1] <= middle <= t.bbox[3] for t in tables)
    ]
    right_edge = max((line["x1"] for line in lines), default=0)
    blocks: list[tuple[float, str, str]] = [(t.bbox[1], "table", _markdown(t.extract())) for t in tables]
    blocks += [(top, "figure", text) for top, text in figures]          # a chart belongs to the section it stands in
    blocks += [(line["top"], *_kind(line, body)) for line in lines]
    blocks.sort(key=lambda b: b[0])

    # Join lines back into paragraphs. A line that stops well before the right edge ended on purpose.
    ends = {line["top"]: line for line in lines}
    out, previous = "", None
    for top, kind, text in blocks:
        if previous is None:
            joiner = ""
        elif kind == previous[1] == "heading" and top - previous[0] < body * 3:
            text, joiner = text.removeprefix("## "), " "          # a heading that wrapped onto a second line
        elif kind == previous[1] == "text":
            before = ends[previous[0]]
            gap = top - before["bottom"] > body * 0.75
            joiner = "\n\n" if gap else "\n" if before["x1"] < right_edge * 0.8 else " "
        else:
            joiner = "\n\n"
        out += joiner + text
        previous = (top, kind)
    return out, warnings


def _kind(line: dict, body: float) -> tuple[str, str]:
    size = statistics.median(c["size"] for c in line["chars"])
    bold = "bold" in line["chars"][0]["fontname"].lower()
    text = line["text"].strip()
    return ("heading", f"## {text}") if size > body * 1.15 and (bold or size > body * 1.4) else ("text", text)


def picture(data: bytes, index: int, dpi: int = 200) -> bytes:
    buf = io.BytesIO()
    with PDFIUM:
        pdf = pdfium.PdfDocument(data)
        try:
            pdf[index].render(scale=dpi / 72).to_pil().save(buf, "PNG")
        finally:
            pdf.close()
    return buf.getvalue()


def _figures(page) -> list[tuple]:
    """Where the pictures are, as (left, top, right, bottom). Charts drawn with lines instead of a picture are not found."""
    boxes = [(max(0, im["x0"]), max(0, im["top"]), min(page.width, im["x1"]), min(page.height, im["bottom"])) for im in page.images]
    return [b for b in boxes if FIGURE[0] <= (b[2] - b[0]) * (b[3] - b[1]) / (page.width * page.height) <= FIGURE[1]]


def _read_figures(data: bytes, index: int, page, reader: Ocr | None) -> tuple[list[tuple[float, str]], list[str]]:
    """Cut each picture out of the page and have it read. Only the picture leaves the building, never the page."""
    boxes = _figures(page)
    if not boxes:
        return [], []
    if reader is None:
        return [], ["picture_not_read"]
    whole, out = Image.open(io.BytesIO(picture(data, index))), []
    for box in boxes:
        buf, zoom = io.BytesIO(), whole.width / page.width
        whole.crop([round(x * zoom) for x in box]).save(buf, "PNG")
        try:
            found = re.sub(r"(?m)^#+ *", "", reader.read(buf.getvalue())).strip()
        except Exception as e:  # noqa: BLE001 - the text of the page is still good, so a picture must not fail the document
            log.warning("A picture on page %s was not read: %s", index + 1, e)
            found = ""
        if not found:
            return out, ["picture_not_read"]
        out.append((box[1], f"Figure, read from a picture: {found}"))
    return out, []


def parse_pdf(data: bytes, ocr: Ocr, max_pages: int, on_page: Callable[[int], None] = lambda n: None, figures: Ocr | None = None) -> list[Page]:
    if not data.startswith(b"%PDF-"):
        raise UnreadableDocument("This is not a PDF file")
    try:
        pdf = pdfplumber.open(io.BytesIO(data))
    except Exception as e:
        raise UnreadableDocument(f"The PDF is damaged or locked: {type(e).__name__}") from e
    with pdf:
        if len(pdf.pages) > max_pages:
            raise UnreadableDocument(f"{len(pdf.pages)} pages is over the limit of {max_pages}")
        pages, body = [], _body_size(pdf)
        for i, page in enumerate(pdf.pages):
            text, warnings = _read_text_page(page, body)
            method = "text"
            if len(text) < MIN_TEXT and page.images:
                text, method = ocr.read(picture(data, i)), "ocr"
            else:
                seen, not_read = _read_figures(data, i, page, figures)
                if seen:
                    text, method = _read_text_page(page, body, seen)[0], "text+figure"
                warnings = warnings + not_read
            pages.append(Page(number=i + 1, text=text, method=method, warnings=warnings))
            on_page(i + 1)
    if not any(p.text.strip() for p in pages):
        raise UnreadableDocument("No readable text on any page")
    return pages
