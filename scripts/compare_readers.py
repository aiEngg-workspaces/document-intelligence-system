"""Who reads a picture best? One photo of an invoice and one chart, read by every reader you have a key for.

    uv run python scripts/compare_readers.py

It checks two things: is every value there, and is each value on the same line as the thing it belongs to? The second one matters more.
"94.2%" alone is not an answer. "September 2026 | 94.2%" is.
"""

import json
import os
import re
import time
from pathlib import Path

from dotenv import load_dotenv

from docintel.adapters.ocr import TesseractOcr
from docintel.adapters.vision import LlamaParseReader, ModelReader
from docintel.ingestion import parse
from docintel.models.gateway import Gateway
from docintel.models.langchain_llm import LangChainLLM
from docintel.platform.tracing import trace

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
OUT = ROOT / "data" / "evals" / "readers.json"
CASES = {
    "A photo of an invoice": ("halvern/invoice-TSL-0447-scan.pdf", [("Invoice number", "TSL-0447"), ("Additional storage", "456.00"), ("Priority support", "900.00"), ("Total", "7,606.00")]),
    "A chart": ("extra/service-report-calder-q3-2026.pdf", [("July 2026", "98.1"), ("August 2026", "97.6"), ("September 2026", "94.2")]),
}


class Keep:
    """Remembers the picture that the parser cut out, so that every reader gets exactly the same one."""

    def read(self, png: bytes) -> str:
        self.png = png
        return "x" * 50


def readers() -> dict:
    out = {"Tesseract (free, local)": (TesseractOcr(), 0)}
    if os.environ.get("MODEL", "offline") != "offline":
        out[f"{os.environ['MODEL'].split(':')[1]} (a model that can see)"] = (ModelReader(Gateway(LangChainLLM(os.environ["MODEL"]))), 0)
    if os.environ.get("LLAMA_CLOUD_API_KEY"):
        out["LlamaParse, agentic"] = (LlamaParseReader("agentic"), 10)
        out["LlamaParse, cost effective"] = (LlamaParseReader("cost_effective"), 3)
    return out


def same_line(text: str, parts: tuple) -> bool:
    rows = re.split(r"\n|</tr>", text)                      # a line of text, a row of Markdown, or a row of HTML
    return any(all(re.search(re.escape(p), row, re.I) for p in parts) for row in rows)


rows = []
for case, (file, wanted) in CASES.items():
    keep = Keep()
    parse.parse_pdf((ROOT / "data" / "samples" / file).read_bytes(), keep, 10, figures=keep)
    for name, (reader, credits) in readers().items():
        started = time.time()
        with trace("compare") as t:
            text = reader.read(keep.png)
        there = sum(all(p.lower() in text.lower() for p in w) for w in wanted)
        together = sum(same_line(text, w) for w in wanted)
        rows.append({"case": case, "reader": name, "values": f"{there}/{len(wanted)}", "in_the_right_place": f"{together}/{len(wanted)}",
                     "seconds": round(time.time() - started, 1), "cost_usd": round(t.cost_usd, 5), "credits": credits, "text": text.strip()})
        print(f"{case:24}{name:42}values {there}/{len(wanted)}   in the right place {together}/{len(wanted)}   "
              f"{rows[-1]['seconds']:>5} s   ${t.cost_usd:.5f}   {credits} credits")
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
print(f"\nSaved, with the full text of every reader -> {OUT.relative_to(ROOT)}")
if not os.environ.get("LLAMA_CLOUD_API_KEY"):
    print("LlamaParse was skipped. Make a free key at https://cloud.llamaindex.ai and put LLAMA_CLOUD_API_KEY=... into .env")
