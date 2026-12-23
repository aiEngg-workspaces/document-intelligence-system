"""What happens to search when the library grows? Same questions, same code, more look-alike documents.

Search only, no language model, so it is free and gives the same result every time. RERANKER=llm tries the paid re-ranker.
Needs:  docintel load core, docintel load library, and docintel load real for the last table.
"""

from __future__ import annotations

import json
import logging
import re
import statistics
import sys
import time

from docintel.config import ROOT
from docintel.container import get_app
from docintel.db import as_json  # noqa: F401
from docintel.retrieval.strategies import retrieve

STRATEGIES = ["naive", "hybrid", "rerank", "advanced"]


def measure(app, tenant: str, cases: list[tuple[str, str, set[int]]]) -> list[dict]:
    """cases: (question, right document, right pages)"""
    rows = []
    for strategy in STRATEGIES:
        first, top5, ms = [], [], []
        for question, document, pages in cases:
            t = time.perf_counter()
            hits = retrieve(app.retriever, strategy, tenant, question)[:5]
            ms.append((time.perf_counter() - t) * 1000)
            right = [h.document == document and h.page in pages for h in hits]
            first.append(bool(right) and right[0])
            top5.append(any(right))
        rows.append({"strategy": strategy, "first": statistics.mean(first), "top5": statistics.mean(top5), "ms": statistics.median(ms)})
    return rows


def show(title: str, cases: int, rows: list[dict]) -> None:
    print(f"\n{title} ({cases} questions)\n{'strategy':12}{'right page is 1st':>20}{'right page in top 5':>22}{'typical ms':>12}")
    for r in rows:
        print(f"{r['strategy']:12}{r['first']:>20.0%}{r['top5']:>22.0%}{r['ms']:>12.0f}", flush=True)


def contract_questions(suppliers: list[tuple[str, str, int]]) -> list[tuple]:
    out = []
    for name, file, page in suppliers:
        out += [(f"How many days of notice do we need to give to end the {name} contract?", file, {page}),
                (f"What is the notice period for termination with {name}?", file, {page})]
    return out


def real_questions(app) -> list[tuple]:
    out, squash = [], lambda s: re.sub(r"\W+", "", s).lower()
    with app.db.tenant("real") as tx:
        pages = tx.all("select d.name, c.page, string_agg(c.text, ' ' order by c.ordinal) as text from chunks c join documents d on d.id = c.document_id "
                       "where c.chunker = 'smart' group by d.name, c.page")
    for t in json.loads((ROOT / "data/real/truth.json").read_text()):
        clause = squash(t["governing_law_clause"])[5:65]            # find the lawyer's clause in our parsed text
        right = {p["page"] for p in pages if p["name"] == t["file"] and clause and clause in squash(p["text"])}
        if right:
            out.append((f"Which law governs the agreement between {t['parties'][0]} and {t['parties'][1]}?", t["file"], right))
    return out


def main() -> None:
    logging.disable(logging.CRITICAL)
    app = get_app()
    small = [("Calder Freight", "msa-calder-freight.pdf", 2), ("Brightwell Components", "msa-brightwell-components.pdf", 2),
             ("Tessaly Cloud", "msa-tessaly-cloud.pdf", 2), ("Orrin Facilities", "msa-orrin-facilities.pdf", 2)]
    truth = json.loads((ROOT / "data/library/truth.json").read_text())
    big = small + [(s["name"], s["file"], s["notice_page"]) for s in truth["suppliers"]]
    report = {}
    for title, tenant, cases in (("4 contracts", "halvern", contract_questions(small)), ("44 contracts and 246 invoices", "halvern-full", contract_questions(big)[::2]),
                                 ("Real contracts from public filings", "real", real_questions(app))):
        if cases:
            report[title] = measure(app, tenant, cases)
            show(title, len(cases), report[title])
    name = "scale-llm.json" if app.settings.reranker == "llm" else "scale.json"
    (ROOT / "data/evals" / name).write_text(json.dumps(report, indent=1))
    app.db.close()


if __name__ == "__main__":
    sys.exit(main())
