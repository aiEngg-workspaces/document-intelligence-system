"""The model gateway, the budget, rate limits, the cache and sign-in."""

import pytest
from conftest import HALVERN, OSTERLY

from docintel.domain import Answer
from docintel.models.gateway import Gateway, ModelUnavailable, Reply
from docintel.platform.cache import AnswerCache
from docintel.platform.guard import (
    Budget,
    BudgetSpent,
    NotAllowed,
    RateLimiter,
    TooFast,
    make_token,
    read_token,
)
from docintel.platform.redact import redact


class Fake:
    def __init__(self, name, fail=0, tokens=("Hello",)):
        self.name, self.fail, self.tokens, self.calls = name, fail, tokens, 0

    def text(self, task, system, user, max_tokens, image=None):
        self.calls += 1
        if self.calls <= self.fail:
            raise TimeoutError("busy")
        return Reply(text=self.name, input_tokens=1_000_000, output_tokens=0)

    def stream(self, task, system, user, max_tokens, on_token):
        self.calls += 1
        for t in self.tokens:
            on_token(t)
        if self.calls <= self.fail:
            raise ConnectionError("cut off")
        return Reply(text="".join(self.tokens))


def gateway(*models, **kw):
    return Gateway(*models, sleep=lambda s: None, **kw)


def test_it_retries_then_succeeds():
    main = Fake("main", fail=2)
    assert gateway(main).text("answer", "", "") == "main" and main.calls == 3


def test_it_switches_to_the_fallback():
    assert gateway(Fake("main", fail=99), None, Fake("backup")).text("answer", "", "") == "backup"


def test_a_wrong_key_is_not_retried():
    main, error = Fake("main"), RuntimeError("invalid key")
    error.status_code = 401
    main.text = lambda *a: (_ for _ in ()).throw(error)
    slept = []
    with pytest.raises(ModelUnavailable):
        Gateway(main, sleep=slept.append).text("answer", "", "")
    assert slept == []


def test_it_gives_a_clear_error_when_everything_is_down():
    with pytest.raises(ModelUnavailable):
        gateway(Fake("main", fail=99)).text("answer", "", "")


def test_easy_tasks_go_to_the_small_model():
    g = gateway(Fake("main"), Fake("small"))
    assert (g.text("rewrite", "", ""), g.text("answer", "", "")) == ("small", "main")


def test_a_half_streamed_answer_is_never_repeated():
    seen, main = [], Fake("main", fail=99)
    with pytest.raises(ModelUnavailable):
        gateway(main).stream("answer", "", "", seen.append)
    assert seen == ["Hello"] and main.calls == 1


def test_spend_is_counted_and_the_budget_stops_the_next_call(app):
    budget = Budget(app.db, daily_usd=0.05)
    g = gateway(Fake("us.amazon.nova-lite-v1:0"), before_call=budget.check, after_call=budget.add)
    g.text("answer", "", "")                                   # one million input tokens at $0.06
    assert budget.spent_today() == pytest.approx(0.06)
    with pytest.raises(BudgetSpent):
        g.text("answer", "", "")


def test_rate_limit_is_per_user(app):
    limiter = RateLimiter(app.db, per_minute=3)
    for _ in range(3):
        limiter.spend("ana")
    with pytest.raises(TooFast):
        limiter.spend("ana")
    limiter.spend("omar")


def test_the_cache_respects_codes_companies_and_changes(library):
    cache, embed = AnswerCache(library.db, similarity=0.5), library.retriever.embedder.query
    ask = "What is the total of invoice INV-2071?"
    cache.put("halvern", "auto", ask, embed(ask), Answer(text="$5,294.70 [1]"))
    get = lambda user, q: cache.get(user.tenant_id, "auto", q, embed(q))  # noqa: E731
    assert get(HALVERN, ask).cached
    assert get(HALVERN, ask.replace("2071", "2098")) is None   # nearly the same sentence, a different invoice
    assert get(OSTERLY, ask) is None
    with library.db.tenant("halvern") as tx:
        tx.all("update documents set updated_at = now() + interval '1 second' where name = 'invoice-INV-2071.pdf'")
    assert get(HALVERN, ask) is None                           # the library changed, so the answer may have too


def test_tokens_cannot_be_forged():
    token = make_token(HALVERN, "secret")
    assert read_token(token, "secret") == HALVERN
    for bad in (token[:-1] + ("0" if token[-1] != "0" else "1"), token.replace(".", "x."), "nonsense", ""):
        with pytest.raises(NotAllowed):
            read_token(bad, "secret")
    with pytest.raises(NotAllowed, match="ended"):
        read_token(make_token(HALVERN, "secret", hours=-1), "secret")


@pytest.mark.parametrize("text, gone", [("Mail ana.b@corp.com now", "ana.b"), ("Pay DE89 3704 0044 0532 0130 00", "3704"), ("Call +1 415 555 0132", "555"),
                                        ("Card 4111 1111 1111 1111", "1111"), ("SSN 078-05-1120", "078")])
def test_personal_data_is_removed_before_storing(text, gone):
    assert gone not in redact(text)


def test_business_numbers_are_kept():
    text = "Invoice INV-2098 for $7,646.40 on 2026-10-09, PO-5561, code E-417"
    assert redact(text) == text


@pytest.mark.parametrize("phone", ["415-555-0132", "(415) 555-0132", "+91 98765 43210", "+1 415 555 0132"])
def test_common_phone_numbers_are_taken_out(phone):
    assert redact(f"Call {phone} today") == "Call [phone] today"


def test_business_numbers_stay():
    text = "Invoice INV-2098 of 2026-10-09, PO-5590, total $7,646.40, 2,400 miles, error E-417, $0.000099"
    assert redact(text) == text
