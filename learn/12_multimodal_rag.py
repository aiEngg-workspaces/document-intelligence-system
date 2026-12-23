"""Multimodal: some pages have no text at all. This scan is a photo of an invoice.

Three ways to read it: OCR (cheap, loses the layout), a vision model (costs more, understands the layout), or page-image embeddings
such as ColPali (search the pictures themselves; more storage, best for charts and forms).
"""

from pathlib import Path

import pypdf
import pypdfium2 as pdfium
import pytesseract
from kit import model
from pydantic import BaseModel

path = Path(__file__).parent.parent / "data/samples/halvern/invoice-TSL-0447-scan.pdf"
print("1. Text layer:", repr(pypdf.PdfReader(path).pages[0].extract_text()), "<- nothing to embed, so nothing to find")

page = pdfium.PdfDocument(path)[0].render(scale=2.5).to_pil()
print("\n2. OCR:\n  ", "\n   ".join(line for line in pytesseract.image_to_string(page, config="--psm 6").splitlines() if "$" in line))


class Invoice(BaseModel):
    supplier: str
    invoice_number: str
    total: float


page.save("/tmp/page.png")
seen = model("Read this invoice.", "Fill in the fields.", Invoice, image=Path("/tmp/page.png").read_bytes())
print("\n3. Vision model:", seen or "(set MODEL in .env to try this)")
