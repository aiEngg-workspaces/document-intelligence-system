"""The one place that chooses. Settings go in, a wired-up application comes out.

Nothing else in the code knows which database, queue or model it is talking to, or whether that is on a laptop or on AWS.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from .assistant import Assistant
from .config import Settings, get_settings
from .db import Database, PostgresDatabase
from .ingestion.pipeline import Pipeline
from .ingestion.service import DocumentService
from .ingestion.worker import Worker
from .models.gateway import LLM, Gateway
from .platform.cache import AnswerCache
from .platform.guard import Budget, RateLimiter
from .platform.tracing import follow
from .ports import Embedder, JobQueue, ObjectStore, Ocr, Reranker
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
    if s.embedder == "bedrock":
        from .adapters.aws import BedrockEmbedder
        return BedrockEmbedder(s.bedrock_embed_model, s.embed_dim, s.aws_region)
    from .adapters.embeddings import FastEmbedder
    return FastEmbedder()


def make_reranker(s: Settings, llm: Gateway) -> Reranker | None:
    if s.reranker == "none":
        return None
    if s.reranker == "llm":
        from .retrieval.llm_rerank import LLMReranker
        return LLMReranker(llm)
    from .adapters.embeddings import CrossEncoderReranker
    return CrossEncoderReranker()


def make_storage(s: Settings, db: Database) -> tuple[ObjectStore, JobQueue]:
    """The first two boxes that moved to the cloud. They move together: S3 announces a new file on SQS, and nowhere else."""
    if s.storage == "s3" and s.queue != "sqs":
        raise ValueError("STORAGE=s3 needs QUEUE=sqs, because S3 puts every new file on that queue")
    if s.storage == "s3":
        from .adapters.aws import S3Store
        store: ObjectStore = S3Store(s.s3_bucket, s.aws_region)
    else:
        from .adapters.storage import LocalStore
        store = LocalStore(s.data_dir / "uploads", s.auth_secret)
    if s.queue == "sqs":
        from .adapters.aws import SqsQueue
        return store, SqsQueue(s.sqs_queue_url, s.aws_region)
    from .adapters.queue import PostgresQueue
    return store, PostgresQueue(db)


def make_readers(s: Settings, llm: Gateway) -> tuple[Ocr, Ocr | None]:
    """Who reads a page that is only a photo, and who reads a chart inside a page."""
    from .adapters.ocr import TesseractOcr
    from .adapters.vision import LlamaParseReader, ModelReader

    ocr: Ocr = TesseractOcr()
    if s.ocr == "textract":
        from .adapters.aws import TextractOcr
        ocr = TextractOcr(s.aws_region)
    elif s.ocr == "llamaparse":
        ocr = LlamaParseReader(s.llamaparse_tier, instead=ocr)
    if s.figures == "llamaparse":
        return ocr, LlamaParseReader(s.llamaparse_tier)
    return ocr, ModelReader(llm) if s.figures == "model" else None


def watch(s: Settings) -> None:
    """Without a key nothing is sent anywhere, and the langfuse package does not even have to be installed."""
    if s.langfuse_public_key:
        from .platform.langfuse import LangfuseFollower
        follow(LangfuseFollower(s.langfuse_public_key, s.langfuse_secret_key, s.langfuse_base_url))


def build(settings: Settings) -> App:
    watch(settings)
    db = PostgresDatabase(settings.database_url, iam_region=settings.aws_region if settings.database_iam else "")
    store, queue = make_storage(settings, db)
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
    retriever = Retriever(Search(db), embedder, make_reranker(settings, llm), llm, settings)
    ocr, figures = make_readers(settings, llm)
    pipeline = Pipeline(db, store, ocr, llm, embedder, settings, figures)
    documents = DocumentService(db, store, queue, settings)
    return App(
        settings=settings, db=db, store=store, queue=queue, documents=documents,
        worker=Worker(db, queue, pipeline, documents, settings),
        retriever=retriever,
        assistant=Assistant(db, llm, retriever, AnswerCache(db, settings.cache_similarity, settings.cache_enabled), settings),
        limiter=RateLimiter(db, settings.requests_per_minute), budget=budget,
    )


@lru_cache
def get_app() -> App:
    return build(get_settings())
