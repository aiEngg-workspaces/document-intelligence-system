"""Search, answers, the agent and tenant isolation."""

import psycopg
import pytest
from conftest import HALVERN, OSTERLY
from langchain_core.messages import AIMessage

from docintel.agents.sql import UnsafeQuery, run_sql
from docintel.agents.tools import Toolbox
from docintel.answering.checks import BadQuestion, cited, ungrounded_numbers
from docintel.domain import Hit
from docintel.models.offline import OfflineLLM, safe_eval
from docintel.retrieval.search import fuse, understand_question
from docintel.retrieval.strategies import STRATEGIES, retrieve


def hit(n, by="vector", text="text"):
    return Hit(chunk_id=n, document_id=str(n), document=f"{n}.pdf", page=1, text=text, found_by=[by])


# ---- isolation: the promise we can never break ----
def test_the_database_hides_other_companies_even_without_a_where(library):
    with library.db.tenant("osterly") as tx:
        assert {r["tenant_id"] for r in tx.all("select tenant_id from chunks")} == {"osterly"}
    with library.db.system() as tx:
        assert tx.all("select * from documents") == []           # no tenant set means no rows, not all rows


def test_nobody_can_write_into_another_company(library):
    with pytest.raises(psycopg.errors.InsufficientPrivilege), library.db.tenant("osterly") as tx:
        tx.all("insert into documents (tenant_id, name, sha256, storage_key) values ('halvern', 'x', 'y', 'z')")


@pytest.mark.parametrize("strategy", [*STRATEGIES, "auto"])
def test_no_strategy_leaks_the_other_companys_price(library, strategy):
    answer = library.assistant.ask(HALVERN, "What does Calder Freight charge Osterly Foods for refrigerated haulage per mile?", strategy)
    assert "2.10" not in answer.text and all("2.10" not in c.quote for c in answer.citations)


# ---- search ----
def test_fusion_rewards_chunks_that_both_searches_found():
    fused = fuse([[hit(1), hit(2), hit(3)], [hit(3, "keyword"), hit(4, "keyword")]])
    assert fused[0].chunk_id == 3 and fused[0].found_by == ["keyword", "vector"]


def test_an_amendment_travels_with_its_contract(library):
    hits = retrieve(library.retriever, "advanced", "halvern", "Calder Freight notice period to terminate for convenience")
    assert {"msa-calder-freight.pdf", "amendment-1-calder-freight.pdf"} <= {h.document for h in hits}


def test_old_policies_are_skipped_unless_asked_for(library):
    names = lambda q: {h.document for h in retrieve(library.retriever, "advanced", "halvern", q)}  # noqa: E731
    assert "travel-policy-2025.pdf" not in names("What is the hotel limit in London?")
    assert "travel-policy-2025.pdf" in names("What was the hotel limit in London in 2025?")


def test_filters_come_from_the_question():
    f = understand_question("When can we leave the Brightwell deal?", ["Brightwell Components", "Calder Freight"])
    assert f.suppliers == ["Brightwell Components"] and f.current_only


def test_exact_codes_are_found_by_words(library):
    assert "E-417" in library.retriever.search.by_words("halvern", "E-417", 3)[0].text


# ---- answers ----
def test_citations_point_at_real_sources():
    citations, warnings = cited("Sixty days [1]. Also this [7].", [hit(1)])
    assert [c.document for c in citations] == ["1.pdf"] and "source 7" in warnings[0]


def test_numbers_must_come_from_the_evidence():
    assert ungrounded_numbers("The cap is $250,000 and 45 days [1]", "capped at $250,000.00") == ["45"]


def test_it_says_so_when_it_does_not_know(library):
    answer = library.assistant.ask(HALVERN, "What is the salary of the chief executive?", "advanced")
    assert answer.abstained and not answer.citations


def test_empty_and_huge_questions_are_refused(library):
    for bad in ("", " a ", "x" * 5000):
        with pytest.raises(BadQuestion):
            library.assistant.ask(HALVERN, bad)


# ---- the agent ----
def test_the_agent_uses_the_amended_price(library):
    answer = library.assistant.ask(HALVERN, "Is invoice INV-2098 billed at the contract price?")
    assert answer.route == "analysis" and "$2.65" in answer.text and "$720.00" in answer.text and answer.grounded


def test_contract_terms_depend_on_the_date(library):
    box = Toolbox(HALVERN, library.db, library.retriever)
    price = lambda day: box.contract_terms("Calder Freight", day)["prices"][0]["price_usd"]  # noqa: E731
    assert (price("2026-06-30"), price("2026-07-01")) == (2.40, 2.65)


def test_an_action_only_becomes_a_request(library):
    answer = library.assistant.ask(HALVERN, "Dispute invoice INV-2098 if it is overcharged")
    assert answer.approval["kind"] == "dispute_invoice"
    with library.db.tenant("halvern") as tx:
        assert tx.one("select status, asked_by from approvals") == {"status": "pending", "asked_by": "ana"}


def test_the_agent_cannot_reach_another_company(library):
    box = Toolbox(OSTERLY, library.db, library.retriever)
    assert box.find_invoices()["invoices"] == []
    assert box.contract_terms("Brightwell")["error"]


def test_a_looping_agent_is_stopped(library, monkeypatch):
    calls = []

    def stubborn(self, messages, tools):
        calls.append(len(tools))
        if not tools:
            return AIMessage("NOT_FOUND"), OfflineLLM().text("x", "", "", 1)
        return AIMessage("", tool_calls=[{"name": "calculate", "args": {"expression": "1+1"}, "id": f"c{len(calls)}"}]), OfflineLLM().text("x", "", "", 1)

    monkeypatch.setattr(OfflineLLM, "chat", stubborn)
    answer = library.assistant.ask(HALVERN, "Compare all invoices")
    assert len(calls) == library.settings.agent_max_steps + 1 and calls[-1] == 0     # the last call had no tools
    assert answer.abstained and any(s["kind"] == "limit" for s in answer.steps)


def test_a_failing_tool_becomes_a_message_the_model_can_read(library):
    tool = {t.name: t for t in Toolbox(HALVERN, library.db, library.retriever).as_tools()}["calculate"]
    assert "error" in tool.invoke({"expression": "__import__('os').system('ls')"})


@pytest.mark.parametrize("text", ["2**9999", "a+1", "print(1)", "(1).real"])
def test_the_calculator_only_does_arithmetic(text):
    with pytest.raises((ValueError, SyntaxError)):
        safe_eval(text)


# ---- text-to-SQL ----
@pytest.mark.parametrize("sql", [
    "delete from invoices", "select 1; drop table documents", "select * from documents", "select * from pg_catalog.pg_roles",
    "select set_config('app.tenant_id', 'osterly', true), * from contracts",
    "with x as (select set_config('app.tenant_id', 'osterly', true)) select * from x, contracts",
    "select pg_sleep(10) from invoices", "select * into copy from invoices", "select * from invoices for update", "not sql at all ((",
])
def test_dangerous_sql_never_reaches_the_database(library, sql):
    with pytest.raises(UnsafeQuery):
        run_sql(library.db, "halvern", sql)


def test_sql_answers_come_from_one_company(library):
    assert {r["supplier"] for r in run_sql(library.db, "halvern", "select supplier from contracts")} == {"Calder Freight", "Brightwell Components"}
    assert run_sql(library.db, "osterly", "select notice_days from contracts") == [{"notice_days": 30}]


def test_a_total_over_many_invoices_uses_sql(library):
    answer = library.assistant.ask(HALVERN, "Which supplier has billed us the most?")
    assert "Calder Freight" in answer.text and "$12,941.10" in answer.text and answer.grounded


def test_like_patterns_survive(library):
    assert run_sql(library.db, "halvern", "select invoice_number from invoices where supplier ilike 'bright%'") == [{"invoice_number": "BW-88342"}]


def test_a_price_is_checked_against_the_contract_of_that_day(library):
    """$2.65 is too much in June and right in August, because an amendment changed the price on 1 July."""
    prices = run_sql(library.db, "halvern", "select price, valid_from, valid_until from contract_prices where item ilike 'road haulage%' order by valid_from")
    assert [float(p["price"]) for p in prices] == [2.40, 2.65]
    assert prices[0]["valid_until"] == prices[1]["valid_from"] == "2026-07-01"
    too_high = run_sql(library.db, "halvern", "select l.invoice_number from invoice_lines l join contract_prices p on p.supplier = l.supplier and "
                       "l.description ilike p.item || '%' and l.invoice_date >= p.valid_from and l.invoice_date < p.valid_until where l.unit_price > p.price")
    assert [r["invoice_number"] for r in too_high] == ["INV-2098"]


def test_an_empty_result_explains_itself(library):
    """The user says "SM-40 servo motor", the invoice says "Servo motor SM-40". An empty answer must not look like a fact."""
    box = Toolbox(HALVERN, library.db, library.retriever)
    miss = box.query_records("select sum(quantity) as n from invoice_lines where description ilike 'full truck road haulage%'")
    assert "one distinctive word" in miss["hint"]
    assert "hint" not in box.query_records("select sum(quantity) as n from invoice_lines where description ilike '%haulage%'")


def test_asking_twice_starts_one_dispute(library):
    propose = [Toolbox(HALVERN, library.db, library.retriever).propose_action("dispute_invoice", "INV-2071", why) for why in ("first", "second")]
    assert propose[0]["approval_id"] == propose[1]["approval_id"]
    with library.db.tenant("halvern") as tx:
        assert [r["payload"]["reason"] for r in tx.all("select payload from approvals where payload->>'invoice_number' = 'INV-2071'")] == ["second"]


def test_many_people_can_ask_at_once(library):
    """Shared objects must not mix up two questions that run at the same time."""
    from concurrent.futures import ThreadPoolExecutor

    asks = [(HALVERN, "What does error E-417 mean?", "Brake"), (OSTERLY, "What does Calder Freight charge per mile for refrigerated haulage?", "2.10")] * 6
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda a: library.assistant.ask(a[0], a[1], use_cache=False).text, asks))
    assert all(want in got for (_, _, want), got in zip(asks, answers, strict=True)), answers
