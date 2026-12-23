"""Search, answers and tenant isolation."""

import psycopg
import pytest
from conftest import HALVERN, OSTERLY

from docintel.answering.checks import BadQuestion, cited, ungrounded_numbers
from docintel.domain import Hit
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

def test_many_people_can_ask_at_once(library):
    """Shared objects must not mix up two questions that run at the same time."""
    from concurrent.futures import ThreadPoolExecutor

    asks = [(HALVERN, "What does error E-417 mean?", "Brake"), (OSTERLY, "What does Calder Freight charge per mile for refrigerated haulage?", "2.10")] * 6
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda a: library.assistant.ask(a[0], a[1]).text, asks))
    assert all(want in got for (_, _, want), got in zip(asks, answers, strict=True)), answers
