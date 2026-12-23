"""Download real contracts, with answers written by lawyers.

CUAD (Contract Understanding Atticus Dataset) by The Atticus Project: 510 commercial contracts from public US filings.
Licence: CC BY 4.0. https://www.atticusprojectai.org/cuad  We take a small set of supplier-style agreements.

Run:  uv run python scripts/get_real_contracts.py [--count 24]
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import urllib.parse
from pathlib import Path

import httpx
import pypdfium2 as pdfium

BASE = "https://huggingface.co/datasets/theatticusproject/cuad/resolve/main/"
KINDS = ("Hosting", "Maintenance", "Supply", "Transportation", "Outsourcing", "Service")
OUT = Path(__file__).resolve().parent.parent / "data" / "real"


def main() -> None:
    args = argparse.ArgumentParser()
    args.add_argument("--count", type=int, default=24)
    count = args.parse_args().count
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.pdf"):
        old.unlink()
    web = httpx.Client(follow_redirects=True, timeout=60)
    listing = web.get("https://huggingface.co/api/datasets/theatticusproject/cuad").json()["siblings"]
    by_name = {Path(s["rfilename"]).stem.lower(): s["rfilename"] for s in listing if s["rfilename"].lower().endswith(".pdf")}
    rows = list(csv.DictReader(io.StringIO(web.get(BASE + "CUAD_v1/master_clauses.csv").text)))

    picked, per_kind = [], dict.fromkeys(KINDS, 0)
    for row in rows:
        path = by_name.get(Path(row["Filename"]).stem.lower(), "")
        kind = next((k for k in KINDS if f"/{k}/" in path), None)
        law, parties = row["Governing Law-Answer"].strip(), re.findall(r"([^;(]+?)\s*\(", row["Parties-Answer"])
        if any(not re.match(r"[A-Za-z]{3}", x.strip()) or '"' in x for x in parties[:2]):
            continue                                     # some names are blacked out in the filing
        if not kind or not law or len(parties) < 2 or per_kind[kind] >= -(-count // len(KINDS)) or len(picked) >= count:
            continue
        data = web.get(BASE + urllib.parse.quote(path)).content
        pages = len(pdfium.PdfDocument(data))
        if pages > 30 or len(data) > 2_000_000:
            continue
        name = re.sub(r"[^A-Za-z0-9]+", "-", Path(path).stem)[:80].strip("-") + ".pdf"
        (OUT / name).write_bytes(data)
        per_kind[kind] += 1
        picked.append({"file": name, "kind": kind, "pages": pages, "title": row["Document Name-Answer"].title(), "parties": [x.strip() for x in parties[:2]],
                       "governing_law": law, "governing_law_clause": row["Governing Law"], "effective_date": row["Effective Date-Answer"],
                       "renewal_notice": row["Notice Period To Terminate Renewal- Answer"]})
        print(f"{pages:3} pages  {kind:15} {picked[-1]['parties'][0]} / {picked[-1]['parties'][1]}  ({law})")
    (OUT / "truth.json").write_text(json.dumps(picked, indent=1))
    print(f"\n{len(picked)} real contracts, {sum(x['pages'] for x in picked)} pages -> {OUT}")


if __name__ == "__main__":
    main()
