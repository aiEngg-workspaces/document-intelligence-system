"""What Langfuse would receive. The real client, with the last step replaced: spans are kept here and nothing is sent."""

import json
import uuid

import pytest
from conftest import HALVERN
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from docintel.platform import tracing
from docintel.platform.langfuse import LangfuseFollower


@pytest.fixture
def sent():
    out = InMemorySpanExporter()
    follower = LangfuseFollower(f"pk-lf-{uuid.uuid4()}", "sk-lf-test", "http://localhost:1", span_exporter=out)
    follower.scores = []
    follower.client.create_score = lambda **k: follower.scores.append(k)
    tracing.follow(follower)
    yield lambda: (follower.client.flush(), out.get_finished_spans())[1]
    tracing.follow(tracing.Nobody())
    follower.client.shutdown()


def kind(span) -> str:
    return span.attributes["langfuse.observation.type"]


def test_one_question_is_one_tree_with_tokens_and_cost(library, sent):
    answer = library.assistant.ask(HALVERN, "What does error E-417 mean?", "advanced", use_cache=False)
    spans = {s.name: s for s in sent()}
    root = spans["ask"]
    assert root.attributes["user.id"] == "ana" and "halvern" in root.attributes["langfuse.trace.tags"]
    assert {s.context.trace_id for s in spans.values()} == {root.context.trace_id}                  # threads included
    assert all(s.parent is not None for s in spans.values() if s is not root)
    assert kind(spans["model:answer"]) == "generation" and kind(spans["search:vector"]) == "retriever"
    assert json.loads(spans["model:answer"].attributes["langfuse.observation.usage_details"])["input"] > 0
    assert "E-417" in root.attributes["langfuse.observation.input"] and answer.text[:20] in root.attributes["langfuse.observation.output"]


def test_personal_data_and_document_text_stay_here(library, sent):
    library.assistant.ask(HALVERN, "What does error E-417 mean? Mail me at ana@halvern.example", "advanced", use_cache=False)
    everything = json.dumps([dict(s.attributes) for s in sent()])
    assert "ana@halvern.example" not in everything and "[email]" in everything
    page = "Grease all joints"                                                                     # on the page next to the answer
    with library.db.tenant("halvern") as tx:
        assert tx.one("select count(*) as n from chunks where text like %(p)s", p=f"%{page}%")["n"] > 0
    assert page not in everything


def test_what_a_tool_was_asked_is_cleaned_too(sent):
    with tracing.trace("ask"), tracing.span("tool:search_documents", query="mail from ana@halvern.example"):
        pass
    step = next(s for s in sent() if s.name.startswith("tool:"))
    assert kind(step) == "tool" and "halvern.example" not in json.dumps(dict(step.attributes)) and "[email]" in json.dumps(dict(step.attributes))


def test_an_error_is_marked_and_still_raised(sent):
    with pytest.raises(TimeoutError), tracing.trace("ask"), tracing.span("model:answer", model="m"):
        raise TimeoutError("slow")
    step = next(s for s in sent() if s.name == "model:answer")
    assert step.attributes["langfuse.observation.level"] == "ERROR"
    assert step.attributes["langfuse.observation.status_message"] == "TimeoutError"      # the kind of error, never its text


def test_every_answer_gets_a_score(library, sent):
    library.assistant.ask(HALVERN, "What does error E-417 mean?", use_cache=False)
    assert [s["name"] for s in tracing._follower.scores] == ["grounded"] and tracing._follower.scores[0]["value"] in (0.0, 1.0)


def test_on_lambda_nothing_waits_in_the_background(sent, monkeypatch):
    """Lambda freezes the program after each request. What was not sent by then is lost."""
    follower, order = tracing._follower, []
    monkeypatch.setattr(follower, "on_lambda", True)
    monkeypatch.setattr(follower.client, "flush", lambda: order.append("flush"))
    monkeypatch.setattr(follower.client, "create_score", lambda **k: order.append("score"))
    with tracing.trace("ask") as t:
        order.append("answer")
    tracing.score(t.id, "grounded", 1.0)
    assert order == ["answer", "flush", "score", "flush"]


def test_without_a_key_nobody_follows(app):
    assert isinstance(tracing._follower, tracing.Nobody)
