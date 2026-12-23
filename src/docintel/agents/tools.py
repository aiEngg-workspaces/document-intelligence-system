"""What the agent can do. Six small tools: five that read, and one that can only ask for permission.

Each tool is tied to one user when it is created, so the model cannot choose whose data it sees.
Tools return errors as text instead of raising, so the model can read the problem and try something else.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date

from langchain_core.tools import StructuredTool

from ..db import Database, as_json
from ..domain import Citation, User
from ..ingestion.understand import to_date
from ..models.offline import safe_eval
from ..platform.tracing import span
from ..retrieval.strategies import Retriever
from .sql import SCHEMA, run_sql


class Toolbox:
    def __init__(self, user: User, db: Database, retriever: Retriever):
        self.user, self.db, self.retriever = user, db, retriever
        self.sources: list[Citation] = []        # everything the agent looked at, for citations
        self.evidence: list[str] = []            # every tool result, for the number check
        self.approval: dict | None = None

    # ---- the tools ----
    def search_documents(self, query: str) -> dict:
        """Search contracts, policies and manuals for text. Use it for rules, clauses and explanations."""
        hits = self.retriever.advanced(self.user.tenant_id, query)
        return {"results": [{"cite_as": self._cite(h.document_id, h.document, h.page, h.section, h.text), "about": h.context,
                             "section": h.section, "text": h.text} for h in hits[:4]]}

    def find_invoices(self, supplier: str = "", invoice_number: str = "") -> dict:
        """Get invoices with their lines, totals and any problems found. Filter by supplier or by invoice number."""
        with self.db.tenant(self.user.tenant_id) as tx:
            rows = tx.all(
                "select d.id, d.name, e.data, e.issues from documents d join extractions e on e.document_id = d.id "
                "where d.doc_type = 'invoice' and (%(s)s = '' or lower(d.supplier) like '%%' || lower(%(s)s) || '%%') "
                "and (%(n)s = '' or upper(e.data->>'invoice_number') = upper(%(n)s)) order by e.data->>'invoice_date' limit 50",
                s=supplier.strip(), n=invoice_number.strip())
        if not rows:
            return {"invoices": [], "note": "No invoice matches. Check the number or the supplier name."}
        out = []
        for r in rows:
            data = as_json(r["data"])
            out.append({"cite_as": self._cite(r["id"], r["name"], 1, "", ""), **data, "issues": as_json(r["issues"])})
        return {"invoices": out}

    def contract_terms(self, supplier: str, on_date: str = "") -> dict:
        """Get the contract terms and prices for a supplier as they stood on a date (YYYY-MM-DD, default today),
        with amendments already applied."""
        with self.db.tenant(self.user.tenant_id) as tx:
            rows = tx.all("select d.id, d.name, d.doc_type, e.data from documents d join extractions e on e.document_id = d.id "
                          "where d.doc_type in ('contract', 'amendment') and lower(d.supplier) like '%%' || lower(%(s)s) || '%%'",
                          s=supplier.strip())
        contract = next((r for r in rows if r["doc_type"] == "contract"), None)
        if contract is None:
            return {"error": f"No contract found for '{supplier}'"}
        terms = {"cite_as": self._cite(contract["id"], contract["name"], 1, "", ""), **as_json(contract["data"]), "amendments_applied": []}
        when = to_date(on_date) or date.today()
        changes = [(to_date(as_json(r["data"]).get("effective_date")), r) for r in rows if r["doc_type"] == "amendment"]
        for effective, r in sorted((c for c in changes if c[0] and c[0] <= when), key=lambda c: c[0]):
            cite = self._cite(r["id"], r["name"], 1, "", "")
            for change in as_json(r["data"])["changes"]:
                self._apply(terms, change)
                terms["amendments_applied"].append({**change, "effective": effective.isoformat(), "cite_as": cite})
        return terms

    def query_records(self, sql: str) -> dict:
        """Run one read-only PostgreSQL SELECT over the extracted fields. Use it to count, add up, rank or compare many
        invoices or contracts. Tables:
        {SCHEMA}"""
        rows = run_sql(self.db, self.user.tenant_id, sql)
        for name in {r["document"] for r in rows if r.get("document")}:
            with self.db.tenant(self.user.tenant_id) as tx:
                if d := tx.one("select id from documents where name = %(n)s", n=name):
                    self._cite(d["id"], name, 1, "", "")
        if not any(v not in (None, 0) for r in rows for v in r.values()):            # tell the model why, so it can try again
            return {"rows": rows, "row_count": len(rows), "hint": "Nothing matched. If you filtered on text, the words may be in "
                    "another order or spelled differently: try one distinctive word, like ilike '%word%'. If not, the answer is zero."}
        return {"rows": rows, "row_count": len(rows)}

    def calculate(self, expression: str) -> dict:
        """Do arithmetic, for example "2400 * (2.95 - 2.65)". Always use this instead of working out numbers yourself."""
        return {"expression": expression, "result": round(safe_eval(expression), 2)}

    def propose_action(self, kind: str, invoice_number: str, reason: str) -> dict:
        """Ask a person to approve an action. kind is "dispute_invoice" or "approve_invoice".
        This does not perform the action. Tell the user that it is waiting for approval."""
        if kind not in ("dispute_invoice", "approve_invoice"):
            return {"error": "kind must be dispute_invoice or approve_invoice"}
        with self.db.tenant(self.user.tenant_id) as tx:
            payload = {"invoice_number": invoice_number, "reason": reason[:1000]}
            row = tx.one("insert into approvals (tenant_id, kind, payload, asked_by) "
                         "values (%(t)s, %(k)s, %(p)s::jsonb, %(u)s) "
                         "on conflict (tenant_id, kind, (payload->>'invoice_number')) "
                         "where status = 'pending' "              # asked twice, waits once
                         "do update set payload = excluded.payload returning id",
                         t=self.user.tenant_id, k=kind, p=json.dumps(payload), u=self.user.id)
        self.approval = {"id": row["id"], "kind": kind, **payload}
        return {"status": "waiting for a person to approve", "approval_id": row["id"]}

    # ---- plumbing ----
    def as_tools(self) -> list[StructuredTool]:
        return [StructuredTool.from_function(self._safe(f), name=f.__name__, description=f.__doc__.replace("{SCHEMA}", SCHEMA))
                for f in (self.search_documents, self.find_invoices, self.contract_terms, self.query_records, self.calculate,
                          self.propose_action)]

    def _safe(self, tool: Callable[..., dict]) -> Callable[..., str]:
        import functools

        @functools.wraps(tool)
        def run(*args, **kwargs) -> str:
            with span(f"tool:{tool.__name__}", **{k: str(v)[:120] for k, v in kwargs.items()}) as s:
                try:
                    result = tool(*args, **kwargs)
                except Exception as e:  # noqa: BLE001
                    s.attributes["error"] = str(e)
                    result = {"error": f"{type(e).__name__}: {e}"}
            text = json.dumps(result, default=str)
            self.evidence.append(text)
            return text

        return run

    def _cite(self, document_id: str, document: str, page: int, section: str, quote: str) -> str:
        for c in self.sources:
            if (c.document_id, c.page, c.section) == (document_id, page, section):
                return f"[{c.number}]"
        self.sources.append(Citation(number=len(self.sources) + 1, document_id=document_id, document=document,
                                     page=page, section=section, quote=quote[:400]))
        return f"[{len(self.sources)}]"

    @staticmethod
    def _apply(terms: dict, change: dict) -> None:
        name = change["term"].lower().strip()
        number = float("".join(ch for ch in change["new"] if ch.isdigit() or ch == ".") or 0)
        for price in terms.get("prices", []):
            if name in price["item"].lower() or price["item"].lower() in name:
                price["price_usd"] = number
                return
        field = name.replace(" ", "_")
        if field in terms:
            terms[field] = int(number)
        elif "notice" in field:
            terms["termination_notice_days"] = int(number)
        elif "payment" in field:
            terms["payment_days"] = int(number)
