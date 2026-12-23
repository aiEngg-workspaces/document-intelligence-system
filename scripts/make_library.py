"""Generate a bigger, messier library: 40 suppliers, 240 invoices, three house styles, planted mistakes.

The 17 hand-made samples are easy to understand. This set is here to hurt. With 4 look-alike contracts, almost any search
finds the right one. With 44, simple search starts answering with the wrong supplier's terms.

Everything is fictional and every run gives the same files. The truth is written to data/library/truth.json.

Run:  uv run python scripts/make_library.py [--suppliers 40] [--invoices 240]
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path

from reportlab.platypus import PageBreak, Paragraph, Spacer

sys.path.insert(0, str(Path(__file__).parent))
from make_samples import BODY, H1, H2, build, contract, invoice, money, scan, table  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "data" / "library"
FIRST = "Aldervane Brindlecote Corrowmere Dunstrand Elmsgarth Fennimoor Garrowick Hestlebrook Ivorden Jarrowfell".split()
SECOND = ["Logistics", "Metals", "Software", "Packaging"]
GOODS = {
    "Logistics": [("Pallet delivery", "each", 38), ("Road haulage", "per mile", 2.3), ("Warehouse storage", "per pallet per month", 14)],
    "Metals": [("Aluminium plate AP-6", "each", 112), ("Steel bracket SB-20", "each", 7.4), ("Copper rod CR-8", "each", 29)],
    "Software": [("Named user licence", "per month", 45), ("Support hours", "per hour", 130), ("Data storage", "per TB per month", 33)],
    "Packaging": [("Foam insert FI-3", "each", 3.6), ("Export crate EC-9", "each", 84), ("Printed sleeve PS-1", "each", 0.9)],
}
NUMBER = {15: "fifteen", 30: "thirty", 45: "forty-five", 60: "sixty", 75: "seventy-five", 90: "ninety", 120: "one hundred and twenty"}


def p(text: str) -> Paragraph:
    return Paragraph(text, BODY)


def letter_style(path: Path, s: dict) -> None:
    """House style B: no numbered clauses, numbers in words, prices in a schedule at the end."""
    build(path, f"Supply Agreement - {s['name']}", [
        Paragraph("Supply Agreement", H1),
        p(f"This agreement is made on {s['effective']} between <b>Halvern Robotics</b> (the \"Customer\") and <b>{s['name']}</b> (the \"Supplier\")."),
        Paragraph("What this agreement covers", H2),
        p(f"The Supplier will provide {s['goods'][0][0].lower()}, {s['goods'][1][0].lower()} and related services as ordered by the Customer from time to time."),
        Paragraph("Getting paid", H2),
        p(f"Undisputed invoices are payable within {s['net']} days of the date we receive them. We may charge {s['late']} a month on anything paid late."),
        Paragraph("Ending the agreement", H2),
        p(f"The first period is an initial term of {s['term']} months. After that, the agreement rolls over for successive periods of {s['renew']} months. "
          f"Either side can walk away without giving a reason, as long as it gives {NUMBER[s['notice']]} ({s['notice']}) days' written notice."),
        PageBreak(),
        Paragraph("If something goes wrong", H2),
        p(f"What either of us can claim from the other in a year is capped at {s['cap']}. Neither of us pays for lost profit."),
        Paragraph("The law", H2),
        p(f"This agreement is governed by the laws of {s['law']}."),
        Paragraph("Schedule 1: prices", H2),
        table([["Item", "Unit", "Price"]] + [[a, b, money(c)] for a, b, c in s["goods"]], [3.2, 1.9, 1.3]),
    ])


def key_terms_style(path: Path, s: dict) -> None:
    """House style C: a key-terms table on page 1, and clauses that only say 'the Notice Period'."""
    build(path, f"Framework Agreement - {s['name']}", [
        Paragraph("Framework Agreement", H1),
        p(f"Made on {s['effective']} between <b>Halvern Robotics</b> (the \"Customer\") and <b>{s['name']}</b> (the \"Supplier\")."),
        Paragraph("Key terms", H2),
        table([["Term", "Value"], ["Initial term", f"{s['term']} months"], ["Renewal period", f"{s['renew']} months"], ["Notice Period", f"{s['notice']} days"],
               ["Payment Period", f"{s['net']} days"], ["Late payment interest", f"{s['late']} per month"], ["Liability Cap", s["cap"]], ["Governing law", s["law"]]], [2.6, 3.0]),
        Spacer(1, 10), PageBreak(),
        Paragraph("1. Payment", H2),
        p("The Customer will pay each undisputed invoice within the Payment Period. Interest runs on late amounts at the rate in the Key terms."),
        Paragraph("2. Termination", H2),
        p("Either party may terminate this agreement for convenience by giving written notice of at least the Notice Period."),
        Paragraph("3. Liability", H2),
        p("Each party's total liability in any 12-month period is limited to the Liability Cap."),
        Paragraph("4. Price list", H2),
        table([["Item", "Unit", "Price"]] + [[a, b, money(c)] for a, b, c in s["goods"]], [3.2, 1.9, 1.3]),
    ])


def numbered_style(path: Path, s: dict) -> None:
    contract(path, customer="Halvern Robotics", supplier=s["name"], services=f"The Supplier will provide {s['goods'][0][0].lower()} and related services.",
             effective=s["effective"], term=s["term"], renew=s["renew"], notice=s["notice"], net=s["net"], late=s["late"], cap=s["cap"], law=s["law"],
             prices=[["Item", "Unit", "Price"]] + [[a, b, money(c)] for a, b, c in s["goods"]],
             sla="The Supplier will meet the agreed service levels in at least 98% of cases each month.",
             sla_remedy="If it does not, the Customer receives a credit of 5% of that month's Fees.", insurance="public liability insurance of at least $2,000,000")


def main() -> None:
    args = argparse.ArgumentParser()
    args.add_argument("--suppliers", type=int, default=40)
    args.add_argument("--invoices", type=int, default=240)
    a = args.parse_args()
    rnd = random.Random(2026)
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.pdf"):
        old.unlink()

    suppliers = []
    for i in range(a.suppliers):
        kind = SECOND[(i // len(FIRST)) % 4]
        style = ("numbered", "letter", "key-terms")[i % 3]
        start = date(2024, 1, 1) + timedelta(days=rnd.randrange(700))
        s = {"name": f"{FIRST[i % len(FIRST)]} {kind}", "style": style, "effective": f"{start.day} {start:%B %Y}", "term": rnd.choice([12, 24, 36]),
             "renew": rnd.choice([6, 12]), "notice": rnd.choice(list(NUMBER)), "net": rnd.choice([15, 30, 45, 60, 75]), "late": rnd.choice(["0.8%", "1.2%", "1.8%"]),
             "cap": f"${rnd.choice([150, 200, 300, 400, 600, 800, 1200]) * 1000:,}", "law": rnd.choice(["the State of Delaware", "the State of New York", "the State of Texas", "England and Wales", "the State of Illinois"]),
             "goods": [(n, u, round(c * rnd.uniform(0.8, 1.25), 2)) for n, u, c in GOODS[kind]]}
        slug = s["name"].lower().replace(" ", "-")
        s["file"] = f"agreement-{slug}.pdf"
        {"numbered": numbered_style, "letter": letter_style, "key-terms": key_terms_style}[style](OUT / s["file"], s)
        s["notice_page"] = {"numbered": 2, "letter": 1, "key-terms": 1}[style]
        suppliers.append(s)

    invoices = []
    for i in range(a.invoices):
        s = suppliers[rnd.randrange(len(suppliers))]
        day = date(2026, 1, 5) + timedelta(days=rnd.randrange(340))
        lines = [(n, rnd.randrange(2, 90), c) for n, _, c in rnd.sample(s["goods"], rnd.choice([1, 2, 3]))]
        problem = {0: "wrong total", 1: "over the contract price"}.get(rnd.randrange(24))
        if problem == "over the contract price":
            n, q, c = lines[0]
            lines[0] = (n, q, round(c * 1.12, 2))
        total = round(sum(round(q * c, 2) for _, q, c in lines), 2)
        printed = round(total + rnd.choice([90, -90, 270]), 2) if problem == "wrong total" else total
        printed = printed if printed > 0 else round(total + 90, 2)           # a negative bill would be too easy to spot
        number = f"{s['name'][:2].upper()}-{10400 + i}"
        file, scanned = OUT / f"invoice-{number}.pdf", i % 20 == 7
        target = OUT / "_clean.pdf" if scanned else file
        invoice(target, supplier=s["name"], number=number, po=f"PO-{7000 + i}", date=day.isoformat(), due=(day + timedelta(days=s["net"])).isoformat(),
                lines=lines, printed_total=printed)
        if scanned:
            scan(target, file)
            target.unlink()
        invoices.append({"file": file.name, "supplier": s["name"], "number": number, "date": day.isoformat(), "total": printed, "problem": problem, "scanned": scanned})
    (OUT / "truth.json").write_text(json.dumps({"suppliers": suppliers, "invoices": invoices}, indent=1))
    print(f"{len(suppliers)} agreements in 3 styles, {len(invoices)} invoices ({sum(bool(x['problem']) for x in invoices)} with a planted mistake, "
          f"{sum(x['scanned'] for x in invoices)} scanned) -> {OUT}")


if __name__ == "__main__":
    main()
