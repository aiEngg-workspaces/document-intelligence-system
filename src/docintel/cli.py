"""Command line.

    docintel migrate              create or update the database
    docintel load [core]          upload the 16 sample documents and process them (--again to process them again)
    docintel load library         the big set: 40 suppliers, 240 invoices   (scripts/make_library.py first)
    docintel load real            real contracts from public filings        (scripts/get_real_contracts.py first)
    docintel ask "question"       ask as Halvern Robotics (--strategy naive|hybrid|..., --tenant osterly)
    docintel worker               process uploads for ever
    docintel serve                run the web app
    docintel eval                 score every strategy on the golden set
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .config import ROOT, get_settings
from .domain import User

DATA = ROOT / "data"

# Each pack is a list of (company, folder).
PACKS = {
    "core": [("halvern", "samples/halvern"), ("osterly", "samples/osterly")],
    "library": [("halvern-full", "samples/halvern"), ("halvern-full", "library")],
    "real": [("real", "real")],
}


def load_pack(app, pack: str, workers: int, again: bool) -> None:
    for tenant, folder in PACKS[pack]:
        files = sorted((DATA / folder).glob("*.pdf"))
        if not files:
            sys.exit(f"data/{folder} is empty. Create it first, see: docintel --help")
        for path in files:
            add_file(app, User(id="loader", tenant_id=tenant, role="reviewer"), path, again)

    def work(_) -> None:                                 # several workers, one queue: this is all it takes to go faster
        while (result := app.worker.run_once(wait_seconds=6)) is not None:
            print(".", end="" if result == "done" else f"({result})", flush=True)

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(work, range(workers)))
    print()
    for tenant in dict.fromkeys(t for t, _ in PACKS[pack]):
        docs = app.documents.list(User(id="loader", tenant_id=tenant))
        counts = Counter(d["status"] for d in docs)
        print(f"{tenant}: {len(docs)} documents, " + ", ".join(f"{n} {s.replace('_', ' ')}" for s, n in counts.items()))
        for d in docs:
            if d["error"]:
                print(f"  {d['name']}: {d['error']}")


def add_file(app, user: User, path: Path, again: bool = False) -> str:
    """The same three steps the browser does: register, upload, done."""
    data = path.read_bytes()
    up = app.documents.start_upload(user, path.name, hashlib.sha256(data).hexdigest(), len(data))
    if not up["duplicate"]:
        with app.db.tenant(user.tenant_id) as tx:
            key = tx.one("select storage_key from documents where id = %(id)s::uuid", id=up["document_id"])["storage_key"]
        app.store.put(key, data)
        if app.settings.storage != "s3":                 # S3 tells the queue by itself. Telling it too would do the work twice
            app.documents.uploaded(user.tenant_id, up["document_id"])
    elif again:
        app.documents.reprocess(user, up["document_id"])
    return up["document_id"]


def main() -> None:
    parser = argparse.ArgumentParser(prog="docintel", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate")
    p = sub.add_parser("load")
    p.add_argument("pack", nargs="?", default="core", choices=PACKS)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--again", action="store_true", help="process documents that are already there once more")
    p = sub.add_parser("ask")
    p.add_argument("question")
    p.add_argument("--strategy", default="auto")
    p.add_argument("--tenant", default="halvern")
    p.add_argument("--trace", action="store_true", help="show every step with its time and cost")
    sub.add_parser("worker")
    p = sub.add_parser("serve")
    p.add_argument("--port", type=int, default=8000)
    p = sub.add_parser("eval")
    p.add_argument("--strategies", default="")
    p.add_argument("--gate", action="store_true", help="fail if quality drops below the agreed line")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(message)s", stream=sys.stderr)

    if args.command == "migrate":
        from .db import migrate
        s = get_settings()
        print("Applied:", ", ".join(migrate(s.admin_database_url, s.embed_dim, s.aws_region if s.database_iam else "")) or "nothing new")
        return
    if args.command == "serve":
        import uvicorn
        uvicorn.run("docintel.api.app:app", port=args.port)
        return

    from .container import get_app
    app = get_app()
    try:
        run(app, args)
    finally:
        app.db.close()


def run(app, args) -> None:
    if args.command == "load":
        load_pack(app, args.pack, args.workers, args.again)
    elif args.command == "worker":
        logging.getLogger("docintel.worker").setLevel(logging.INFO)
        app.worker.run_forever()
    elif args.command == "ask":
        answer = app.assistant.ask(User(id="cli", tenant_id=args.tenant), args.question, args.strategy, use_cache=False,
                                   on_step=lambda s: print("  ·", {k: v for k, v in s.items() if k != "kind"}, file=sys.stderr))
        print(f"\n{answer.text}\n")
        for c in answer.citations:
            print(f"  [{c.number}] {c.document}, page {c.page}" + (f", {c.section}" if c.section else ""))
        for w in answer.warnings:
            print(f"  ! {w}")
        print(f"  {answer.route} · {answer.strategy} · {answer.latency_ms} ms · ${answer.cost_usd:.5f}")
        if args.trace:
            with app.db.tenant(args.tenant) as tx:
                from .db import as_json
                for s in as_json(tx.one("select body from traces where id = %(id)s", id=answer.trace_id)["body"])["spans"]:
                    print(f"  {s['ms']:6} ms  {'  ' * s['depth']}{s['name']}  {s['attributes'] or ''}")
    elif args.command == "eval":
        from .evals.run import run_eval
        sys.exit(run_eval(app, [s for s in args.strategies.split(",") if s], gate=args.gate))
