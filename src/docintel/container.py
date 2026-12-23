"""The one place that chooses. Settings go in, a wired-up application comes out.

Nothing else in the code knows which database, queue or model it is talking to.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from .adapters.ocr import TesseractOcr
from .adapters.queue import PostgresQueue
from .adapters.storage import LocalStore
from .assistant import Assistant
from .config import Settings, get_settings
from .db import Database, PostgresDatabase
from .ingestion.pipeline import Pipeline
from .ingestion.service import DocumentService
from .ingestion.worker import Worker
from .models.gateway import LLM, Gateway
from .platform.cache import AnswerCache
from .platform.guard import Budget, RateLimiter
from .ports import Embedder, JobQueue, ObjectStore, Reranker
from .retrieval.search import Search
from .retrieval.strategies import Retriever


@dataclass
class App:
    settings: Settings
    db: Database
    store: ObjectStore
    queue: JobQueue
    documents: DocumentService
    worker: Worker
    retriever: Retriever
    assistant: Assistant
    limiter: RateLimiter
    budget: Budget


def make_llm(name: str) -> LLM:
    if name == "offline":
        from .models.offline import OfflineLLM
        return OfflineLLM()
    from .models.langchain_llm import LangChainLLM
    return LangChainLLM(name)


def make_embedder(s: Settings) -> Embedder:
    if s.embedder == "hash":
        from .adapters.embeddings import HashEmbedder
        return HashEmbedder(s.embed_dim)
    if s.embedder == "openai":
        from .adapters.embeddings import OpenAIEmbedder
        return OpenAIEmbedder(s.embed_dim)
    from .adapters.embeddings import FastEmbedder
    return FastEmbedder()


def make_reranker(s: Settings) -> Reranker | None:
    if s.reranker == "none":
        return None
    from .adapters.embeddings import CrossEncoderReranker
    return CrossEncoderReranker()


def build(settings: Settings) -> App:
    db = PostgresDatabase(settings.database_url)
    store, queue, ocr = LocalStore(settings.data_dir / "uploads", settings.auth_secret), PostgresQueue(db), TesseractOcr()
    budget = Budget(db, settings.daily_budget_usd)
    llm = Gateway(
        main=make_llm(settings.model),
        small=make_llm(settings.small_model) if settings.small_model else None,
        fallback=make_llm(settings.fallback_model) if settings.fallback_model else None,
        before_call=budget.check, after_call=budget.add,
    )
    embedder = make_embedder(settings)
    if embedder.dim != settings.embed_dim:
        raise ValueError(f"EMBED_DIM is {settings.embed_dim} but {embedder.name} makes {embedder.dim} numbers")
    retriever = Retriever(Search(db), embedder, make_reranker(settings), llm, settings)
    pipeline = Pipeline(db, store, ocr, llm, embedder, settings)
    return App(
        settings=settings, db=db, store=store, queue=queue,
        documents=DocumentService(db, store, queue, settings),
        worker=Worker(db, queue, pipeline, settings),
        retriever=retriever,
        assistant=Assistant(db, llm, retriever, AnswerCache(db, settings.cache_similarity, settings.cache_enabled), settings),
        limiter=RateLimiter(db, settings.requests_per_minute), budget=budget,
    )


@lru_cache
def get_app() -> App:
    return build(get_settings())
