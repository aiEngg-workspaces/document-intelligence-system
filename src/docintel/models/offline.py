"""A stand-in for a language model: rules, not intelligence. Free, instant and always the same.

It exists so that anyone can run the whole system without a key, and so the tests never call a paid API.
It gives the same shapes of output as a real model, so nothing else in the code knows the difference.
Do not judge answer quality with it. For that, set MODEL to a real one.
"""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Callable

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from pydantic import BaseModel

from .gateway import Reply

STOP = set("a an and are as at be by can do does for from has have how i if in is it its me my of on or our per "
           "that the their this to under us was we what when where which who whom will with you your much many "
           "long should there any all use used tell say says give".split())
INVOICE_NO = re.compile(r"\b(?:INV|BW|OR|TSL)-\d+\b", re.I)


def words(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9][a-z0-9\-\.]*[a-z0-9]|[a-z0-9]", text.lower()):
        if w in STOP:
            continue
        out.append(re.sub(r"(ing|ed|es|s)$", "", w) if len(w) > 4 else w)
    return out


def _tokens(text: str) -> int:
    return max(1, len(text) // 4)


def _find(pattern: str, text: str, cast=str):
    m = re.search(pattern, text, re.I | re.S)
    if not m:
        return None
    value = " ".join(m.group(1).split()).strip(" .,")
    return cast(value.replace(",", "")) if cast in (int, float) else value


class OfflineLLM:
    name = "offline"

    # ---- the LLM port ----
    def text(self, task: str, system: str, user: str, max_tokens: int, image: bytes | None = None) -> Reply:
        if image is not None:
            return Reply()                       # it cannot see. Empty means "not read", and a person is told
        text = {"answer": self._answer, "rewrite": self._rewrite, "hyde": self._question}.get(task, self._question)(user)
        return Reply(text=text, input_tokens=_tokens(system + user), output_tokens=_tokens(text))

    def stream(self, task: str, system: str, user: str, max_tokens: int, on_token: Callable[[str], None]) -> Reply:
        reply = self.text(task, system, user, max_tokens)
        for word in re.findall(r"\S+\s*", reply.text):
            on_token(word)
        return reply

    def structured[T: BaseModel](self, task: str, system: str, user: str, schema: type[T]) -> tuple[T, Reply]:
        data = {"classify": self._classify, "extract": self._extract, "route": self._route, "grade": self._grade,
                "rerank": self._rerank, "rewrite": self._rewrites}[task](user, schema)
        out = schema.model_validate(data)
        return out, Reply(input_tokens=_tokens(system + user), output_tokens=_tokens(out.model_dump_json()))

    def chat(self, messages: list[BaseMessage], tools: list) -> tuple[AIMessage, Reply]:
        message = self._agent(messages)
        size = sum(_tokens(str(m.content)) for m in messages)
        return message, Reply(text=str(message.content), input_tokens=size, output_tokens=_tokens(str(message.content)) + 20)

    # ---- understanding documents ----
    @staticmethod
    def _classify(text: str, _) -> dict:
        head = text[:1500].lower()
        for kind, marks in {
            "invoice": ("invoice number", "bill to"), "amendment": ("amendment no",),
            "manual": ("operator manual",), "contract": ("agreement", "between"), "policy": ("policy",),
        }.items():
            if all(m in head for m in marks):
                return {"doc_type": kind, "confidence": 0.97}
        return {"doc_type": "other", "confidence": 0.5}

    def _extract(self, text: str, schema: type[BaseModel]) -> dict:
        t = re.sub(r"[*_]", "", text)
        kind = schema.__name__
        if kind == "Invoice":
            rows = re.findall(r"^\|?\s*(.+?)\s*\|?\s+([\d,]+)\s*\|?\s+\$([\d,.]+)\s*\|?\s+\$([\d,.]+)", t, re.M)
            extra = re.search(r"(Fuel surcharge[^|$\n]*?)\s*[|\s]*\$([\d,.]+)", t)
            num = lambda x: float(x.replace(",", ""))  # noqa: E731
            return {
                "supplier": _find(r"From:\s*(.+?)\s*(?:\n|Bill to)", t), "invoice_number": _find(r"Invoice number:\s*(\S+)", t),
                "po_number": _find(r"Purchase order:\s*(\S+)", t), "invoice_date": _find(r"Invoice date:\s*(\S+)", t),
                "due_date": _find(r"Due date:\s*(\S+)", t),
                "lines": [{"description": a.strip(" |"), "quantity": num(b), "unit_price": num(c), "amount": num(d)}
                          for a, b, c, d in rows],
                "surcharge": num(extra.group(2)) if extra else 0,
                "total": _find(r"Total due[^$]*\$([\d,.]+)", t, float), "currency": "USD",
            }
        if kind == "Contract":
            return {
                "supplier": _find(r"and\s+([A-Z][\w ]+?)\s+\(the \"Supplier\"\)", t),
                "customer": _find(r"between\s+([A-Z][\w ]+?)\s+\(the \"Customer\"\)", t),
                "effective_date": _find(r"made on (\d+ \w+ \d{4})", t),
                "term_months": _find(r"initial term of (\d+) months", t, int) or _find(r"Initial term \| (\d+) months", t, int),
                "renewal_months": _find(r"successive periods of (\d+) months", t, int),
                "termination_notice_days": _find(r"(?:at least |\()(\d+)\)? days' written notice", t, int) or _find(r"Notice Period \| (\d+) days", t, int),
                "payment_days": _find(r"payable within (\d+) days", t, int) or _find(r"Payment Period \| (\d+) days", t, int),
                "liability_cap_usd": _find(r"capped at \$([\d,]+)", t, float) or _find(r"Liability Cap \| \$([\d,]+)", t, float),
                "governing_law": _find(r"governed by the laws of ([^.]+)\.", t),
                "prices": [{"item": a.strip(), "unit": b.strip(), "price_usd": float(c.replace(",", ""))}
                           for a, b, c in re.findall(r"^\| ([^|\n]+?) \| ([^|\n]+?) \| \$([\d,.]+) \|", t, re.M)],
            }
        if kind == "Amendment":
            changes = []
            if m := re.search(r"road haulage, full truck, changes from \$([\d.]+) per mile to\s+\$([\d.]+)", t):
                changes.append({"term": "Road haulage, full truck", "old": m.group(1), "new": m.group(2)})
            if m := re.search(r"changes from (\d+) days to (\d+) days", t):
                changes.append({"term": "termination_notice_days", "old": m.group(1), "new": m.group(2)})
            return {"supplier": _find(r"and\s+([A-Z][\w ]+?)\s+\(the \"Supplier\"\)", t),
                    "effective_date": _find(r"takes effect on (\d+ \w+ \d{4})", t), "changes": changes}
        return {"title": _find(r"##\s*(.+?)\n", text + "\n") or "Untitled",
                "effective_from": _find(r"(?:on or after|between) (\d+ \w+ \d{4})", t),
                "replaces": _find(r"It replaces the ([\w ]+?)\.", t)}

    # ---- search helpers ----
    @staticmethod
    def _question(user: str) -> str:
        m = re.search(r"<question>(.*?)</question>", user, re.S)
        return (m.group(1) if m else user).strip()

    def _rewrite(self, user: str) -> str:
        return self._rewrites(user, None)["queries"][0]

    def _rewrites(self, user: str, _) -> dict:
        q = self._question(user)
        swaps = {"notice": "termination notice period", "cancel": "terminate the agreement", "hotel": "accommodation limit",
                 "stops": "halts error", "pay": "payment terms", "leave": "terminate"}
        extra = " ".join(v for k, v in swaps.items() if k in q.lower())
        return {"queries": [f"{q} {extra}".strip(), " ".join(words(q))]}

    def _grade(self, user: str, _) -> dict:
        q = set(words(self._question(user)))
        src = set(words(re.sub(r"<question>.*?</question>", "", user, flags=re.S)))
        share = len(q & src) / max(1, len(q))
        return {"verdict": "enough" if share >= 0.6 else "not_enough", "missing": ", ".join(sorted(q - src)[:4])}

    def _rerank(self, user: str, _) -> dict:
        q = set(words(self._question(user)))
        scores = []
        for n, body in re.findall(r'<source id="(\d+)"[^>]*>(.*?)</source>', user, re.S):
            scores.append({"id": int(n), "score": round(len(q & set(words(body))) / max(1, len(q)), 3)})
        return {"ids": [s["id"] for s in sorted(scores, key=lambda s: s["score"], reverse=True)][:8]}

    @staticmethod
    def _route(user: str, _) -> dict:
        q = user.lower()
        analysis = INVOICE_NO.search(user) or re.search(
            r"\b(total|sum|how much (did|have) we|spen[dt]|compare|overcharg|over-?bill|dispute|all invoices|which invoices|which supplier|how many invoices|average)\b", q)
        return {"route": "analysis" if analysis else "lookup"}

    def _answer(self, user: str) -> str:
        """Pick the source sentences that share the most rare words with the question."""
        q = set(words(self._question(user)))
        sources = re.findall(r'<source id="(\d+)"([^>]*)>(.*?)</source>', user, re.S)
        lines: list[tuple[int, str, set[str]]] = []
        for n, attrs, body in sources:
            head = set(words(attrs))
            for sentence in re.split(r"(?<=[.!?])\s+|\n+", body):
                if len(sentence.strip()) > 12 and not re.fullmatch(r"[\s|:\-]+", sentence):
                    lines.append((int(n), sentence.strip(" |#"), set(words(sentence)) | head))
        if not lines or not q:
            return "NOT_FOUND"
        seen_in = {w: sum(w in ws for *_, ws in lines) or 1 for w in q}
        def score(i: int) -> float:
            n, _, ws = lines[i]
            return sum(1 / seen_in[w] ** 0.5 for w in q & ws) / (1 + 0.05 * n)
        best = sorted(range(len(lines)), key=score, reverse=True)
        covered = len(q & set().union(*(lines[i][2] for i in best[:3]))) / len(q)
        if covered < 0.5:
            return "NOT_FOUND"
        n, sentence, _ = lines[best[0]]
        return f"{re.sub(r'\s*\|\s*', ': ', sentence, count=1).replace(' | ', ', ')} [{n}]"

    # ---- a scripted agent: the same loop as a real one, with the thinking replaced by rules ----
    def _agent(self, messages: list[BaseMessage]) -> AIMessage:
        question = next(str(m.content) for m in messages if isinstance(m, HumanMessage))
        q = question.lower()
        results: dict[str, dict] = {}
        for m in messages:
            if isinstance(m, ToolMessage):
                try:
                    results[m.name or ""] = json.loads(str(m.content))
                except json.JSONDecodeError:
                    results[m.name or ""] = {"text": str(m.content)}

        def call(name: str, **args) -> AIMessage:
            return AIMessage("", tool_calls=[{"name": name, "args": args, "id": f"call_{len(messages)}"}])

        number = INVOICE_NO.search(question)
        if not number:
            if re.search(r"which supplier|most|how many invoices|average|per supplier|by supplier", q):
                if "query_records" not in results:
                    month = re.search(r"in (january|february|march|april|may|june|july|august|september|october|november|december) (\d{4})", q)
                    where = f" where to_char(invoice_date, 'FMmonth YYYY') = '{month.group(1)} {month.group(2)}'" if month else ""
                    sql = (f"select count(*) as invoices, sum(total) as total from invoices{where}" if "how many" in q else
                           f"select supplier, sum(total) as total, count(*) as invoices from invoices{where} group by supplier order by total desc")
                    return call("query_records", sql=sql)
                rows = results["query_records"].get("rows", [])
                if not rows:
                    return AIMessage("NOT_FOUND")
                top = rows[0]
                return AIMessage(f"{top['supplier']} has billed the most: ${top['total']:,.2f} over {top['invoices']} invoices." if "supplier" in top
                                 else f"{top['invoices']} invoices, ${top['total'] or 0:,.2f} in total.")
            supplier = _find(r"(calder freight|brightwell components|tessaly cloud|orrin facilities)", question)
            if "find_invoices" not in results:
                return call("find_invoices", **({"supplier": supplier.title()} if supplier else {}))
            invoices = results["find_invoices"].get("invoices", [])
            if len(invoices) > 1 and "calculate" not in results:
                return call("calculate", expression=" + ".join(str(i["total"]) for i in invoices))
            total = results.get("calculate", {}).get("result", invoices[0]["total"] if invoices else 0)
            names = ", ".join(i["invoice_number"] for i in invoices)
            return AIMessage(f"{len(invoices)} invoices, ${total:,.2f} in total: {names}." if invoices else "NOT_FOUND")

        if "find_invoices" not in results:
            return call("find_invoices", invoice_number=number.group(0).upper())
        found = results["find_invoices"].get("invoices", [])
        if not found:
            return AIMessage("NOT_FOUND")
        inv = found[0]
        if re.search(r"approv|who", q) and "search_documents" not in results:
            return call("search_documents", query="Who can approve an invoice, by invoice total")
        if re.search(r"contract|price|match|correct|charg|bill|disput|pay", q) and "contract_terms" not in results:
            return call("contract_terms", supplier=inv["supplier"], on_date=inv["invoice_date"])
        problems = []
        for line in inv.get("lines", []):
            for price in results.get("contract_terms", {}).get("prices", []):
                if price["item"].lower() in line["description"].lower() and line["unit_price"] > price["price_usd"]:
                    if "calculate" not in results:
                        return call("calculate", expression=f"{line['quantity']} * ({line['unit_price']} - {price['price_usd']})")
                    over = results["calculate"]["result"]
                    problems.append(f"it charges ${line['unit_price']:.2f} for {price['item'].lower()}, but the contract "
                                    f"price is ${price['price_usd']:.2f}, which is ${over:,.2f} too much before surcharge")
        problems += [i["message"] for i in inv.get("issues", [])]
        if problems and "disput" in q and "propose_action" not in results:
            return call("propose_action", kind="dispute_invoice", invoice_number=inv["invoice_number"], reason="; ".join(problems))
        text = f"Invoice {inv['invoice_number']} from {inv['supplier']} is for ${inv['total']:,.2f}"
        text += f": {'; '.join(problems)}." if problems else "; no problem found against the contract."
        if "search_documents" in results:
            who = "VP Finance" if inv["total"] > 25000 else "a department director" if inv["total"] >= 5000 else "a team manager"
            text += f" At this amount the approver is {who}."
        if "propose_action" in results:
            text += " I prepared a dispute. It needs a person to approve it."
        return AIMessage(text)


def safe_eval(expression: str) -> float:
    """Arithmetic only. Never eval() text that a model wrote."""
    ops = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
           ast.Div: lambda a, b: a / b, ast.USub: lambda a: -a}

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            return ops[type(node.op)](walk(node.left), walk(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in ops:
            return ops[type(node.op)](walk(node.operand))
        raise ValueError("Only + - * / and numbers are allowed")

    return walk(ast.parse(expression.replace(",", "").replace("$", ""), mode="eval"))
