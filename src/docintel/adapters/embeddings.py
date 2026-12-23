"""Embedder and Reranker adapters that run on your laptop, free of charge."""

from __future__ import annotations

import hashlib
import logging
import math
import re

from ..domain import Hit
from ..models.prices import cost_usd
from ..platform.tracing import add_usage

logging.getLogger("huggingface_hub").setLevel(logging.ERROR)      # the models are public; no account is needed


class HashEmbedder:
    """Counts words into buckets. It knows nothing about meaning; tests use it because it is instant."""

    name = "hash"

    def __init__(self, dim: int = 384):
        self.dim = dim

    def _one(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        for w in re.findall(r"[a-z0-9\-]+", text.lower()):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % self.dim] += 1.0
        size = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / size for x in v]

    def documents(self, texts: list[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]

    def query(self, text: str) -> list[float]:
        return self._one(text)


class FastEmbedder:
    """bge-small: a real embedding model, about 70 MB, running on the CPU."""

    name = "fastembed:bge-small-en-v1.5"
    dim = 384

    def __init__(self):
        from fastembed import TextEmbedding

        self.model = TextEmbedding("BAAI/bge-small-en-v1.5")

    def documents(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self.model.embed(texts, batch_size=16)]

    def query(self, text: str) -> list[float]:
        return next(iter(self.model.query_embed(text))).tolist()


class OpenAIEmbedder:
    name = "openai:text-embedding-3-small"

    def __init__(self, dim: int):
        from openai import OpenAI

        self.client, self.dim = OpenAI(), dim

    def documents(self, texts: list[str]) -> list[list[float]]:
        out = self.client.embeddings.create(model="text-embedding-3-small", input=texts, dimensions=self.dim)
        add_usage(out.usage.total_tokens, 0, cost_usd("text-embedding-3-small", out.usage.total_tokens, 0))
        return [d.embedding for d in out.data]

    def query(self, text: str) -> list[float]:
        return self.documents([text])[0]


class CrossEncoderReranker:
    """Reads the question and one chunk together, which is slower and more accurate than comparing vectors."""

    def __init__(self):
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self.model = TextCrossEncoder("Xenova/ms-marco-MiniLM-L-6-v2")

    def rank(self, query: str, hits: list[Hit]) -> list[Hit]:
        if not hits:
            return []
        scores = self.model.rerank(query, [f"{h.context}\n{h.section}\n{h.text}" for h in hits])
        scored = [h.model_copy(update={"score": 1 / (1 + math.exp(-s))}) for h, s in zip(hits, scores, strict=True)]
        return sorted(scored, key=lambda h: h.score, reverse=True)
