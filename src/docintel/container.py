"""The one place that chooses. Settings go in, a wired-up application comes out.

Nothing else in the code knows which database, queue or model it is talking to.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from .adapters.queue import PostgresQueue
from .adapters.storage import LocalStore
from .config import Settings, get_settings
from .db import Database, PostgresDatabase
from .ingestion.pipeline import Pipeline
from .ingestion.service import DocumentService
from .ingestion.worker import Worker
from .ports import Embedder, JobQueue, ObjectStore


@dataclass
class App:
    settings: Settings
    db: Database
    store: ObjectStore
    queue: JobQueue
    documents: DocumentService
    worker: Worker


def make_embedder(s: Settings) -> Embedder:
    if s.embedder == "hash":
        from .adapters.embeddings import HashEmbedder
        return HashEmbedder(s.embed_dim)
    from .adapters.embeddings import FastEmbedder
    return FastEmbedder()


def build(settings: Settings) -> App:
    db = PostgresDatabase(settings.database_url)
    store, queue = LocalStore(settings.data_dir / "uploads", settings.auth_secret), PostgresQueue(db)
    embedder = make_embedder(settings)
    if embedder.dim != settings.embed_dim:
        raise ValueError(f"EMBED_DIM is {settings.embed_dim} but {embedder.name} makes {embedder.dim} numbers")
    pipeline = Pipeline(db, store, embedder, settings)
    return App(
        settings=settings, db=db, store=store, queue=queue,
        documents=DocumentService(db, store, queue, settings),
        worker=Worker(db, queue, pipeline, settings),
    )


@lru_cache
def get_app() -> App:
    return build(get_settings())
