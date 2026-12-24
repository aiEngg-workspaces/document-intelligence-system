"""Run the golden set against every strategy and print a scoreboard.

    docintel eval                                 all strategies
    docintel eval --strategies naive,advanced     just these
    docintel eval --gate                          for CI: exit 1 if quality is below the line
"""

from __future__ import annotations

import json
import statistics
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from ..answering.answerer import answer
from ..config import ROOT
from ..db import as_json
from ..domain import User
from ..models.prices import price_of
from ..platform.tracing import score as score_trace
from ..platform.tracing import trace
from ..retrieval.strategies import retrieve
from .metrics import contains, correct, field_accuracy, recall, reciprocal_rank

FOLDER = ROOT / "data" / "evals"
DEFAULT = ["naive", "hybrid", "rerank", "advanced", "corrective", "long_context", "auto"]

# The line below which a change does not ship. Set from a measured run, a little under it.
GATE = {"strategy": "advanced", "recall": 0.90, "field_accuracy": 0.95}


def golden() -> list[dict]:
    return [json.loads(line) for line in (FOLDER / "golden.jsonl").read_text().splitlines() if line]


def score_strategy(app, strategy: str, cases: list[dict]) -> dict:
    def score(case: dict) -> dict:
        user, hits = User(id="eval", tenant_id=case["tenant"]), []
        if strategy == "auto":
            result = app.assistant.ask(user, case["question"], use_cache=False)
        else:                                                 # the same two steps as a lookup, but we keep the search results
            with trace("eval", user="eval", company=case["tenant"], strategy=strategy) as t:
                hits = retrieve(app.retriever, strategy, user.tenant_id, case["question"])
                result = answer(app.assistant.llm, case["question"], hits)
                t.question, t.answer = case["question"], result.text
            result = result.model_copy(update={"trace_id": t.id, "cost_usd": t.cost_usd, "latency_ms": t.ms})
        right = correct(result, case)
        score_trace(result.trace_id, "correct", float(right), case["id"])                       # in Langfuse: filter on 0 and read why
        return {
            "id": case["id"], "kind": case["kind"], "question": case["question"], "answer": result.text, "correct": right,
            "leak": any(contains(result.text, bad) for bad in case["never"]), "abstain_case": case["abstain"], "grounded": result.grounded,
            "recall": recall(hits, case["docs"]) if hits else None, "rr": reciprocal_rank(hits, case["docs"]) if hits else None,
            "ms": result.latency_ms, "cost": result.cost_usd, "route": result.route,
        }

    with ThreadPoolExecutor(6) as pool:
        rows = list(pool.map(score, cases))
    by_kind = defaultdict(list)
    for r in rows:
        by_kind[r["kind"]].append(r["correct"])
    mean = lambda xs: round(statistics.mean(xs), 3) if xs else None  # noqa: E731
    return {
        "strategy": strategy, "questions": len(rows), "correct": mean([r["correct"] for r in rows]),
        "recall": mean([r["recall"] for r in rows if r["recall"] is not None]),
        "mrr": mean([r["rr"] for r in rows if r["rr"] is not None]),
        "abstained_right": mean([r["correct"] for r in rows if r["abstain_case"]]),
        "p50_ms": int(statistics.median(r["ms"] for r in rows)), "cost_per_1000": round(1000 * statistics.mean(r["cost"] for r in rows), 3),
        "by_kind": {k: mean(v) for k, v in by_kind.items()}, "rows": rows,
    }


def score_fields(app) -> dict:
    expected = json.loads((FOLDER / "fields.json").read_text())
    right = total = 0
    wrong = []
    with app.db.tenant("halvern") as tx:
        found = {r["name"]: as_json(r["data"]) for r in
                 tx.all("select d.name, e.data from documents d join extractions e on e.document_id = d.id")}
    for name, fields in expected.items():
        r, t = field_accuracy(fields, found.get(name, {}))
        right, total = right + r, total + t
        if r < t:
            wrong.append(name)
    return {"right": right, "total": total, "accuracy": round(right / total, 3), "documents_with_errors": wrong}


def run_eval(app, strategies: list[str], gate: bool = False) -> int:
    cases, model = golden(), app.settings.model
    fields = score_fields(app)
    print(f"\nModel: {model}   Embeddings: {app.retriever.embedder.name}   Questions: {len(cases)}")
    print(f"Extraction: {fields['right']} of {fields['total']} fields right {fields['documents_with_errors'] or ''}\n")
    print(f"{'strategy':14}{'correct':>9}{'recall':>9}{'mrr':>7}{'says no':>9}{'p50 ms':>8}{'$ / 1,000':>11}")
    results = []
    for name in strategies or DEFAULT:
        r = score_strategy(app, name, cases)
        results.append(r)
        show = lambda v: "-" if v is None else f"{v:.0%}"  # noqa: E731
        print(f"{name:14}{show(r['correct']):>9}{show(r['recall']):>9}{r['mrr'] or 0:>7.2f}{show(r['abstained_right']):>9}"
              f"{r['p50_ms']:>8}{r['cost_per_1000']:>11.3f}", flush=True)
    if model != "offline" and price_of(model) is None:
        print("\nPrice unknown for this model, so the cost column is 0. Add it to models/prices.py.")

    report = {"at": datetime.now(UTC).isoformat(timespec="seconds"), "model": model, "embedder": app.retriever.embedder.name,
              "fields": fields, "strategies": results}
    out = Path(FOLDER / f"results-{model.split(':')[-1].replace('/', '-') if ':' in model else model}.json")
    out.write_text(json.dumps(report, indent=1))
    print(f"\nSaved to {out.relative_to(ROOT)}")

    if gate:
        main = next((r for r in results if r["strategy"] == GATE["strategy"]), None)
        problems = []
        if main is None or (main["recall"] or 0) < GATE["recall"]:
            problems.append(f"recall is below {GATE['recall']:.0%}")
        if fields["accuracy"] < GATE["field_accuracy"]:
            problems.append(f"field accuracy is below {GATE['field_accuracy']:.0%}")
        if any(row["leak"] for r in results for row in r["rows"] if row["id"].startswith("tenant")):
            problems.append("one company's data reached another")        # never negotiable, whatever the averages say
        print("GATE:", "; ".join(problems) if problems else "passed")
        return 1 if problems else 0
    return 0
