"""Naive RAG in one file: read, cut, embed, find the closest five, answer.

    uv run python -m docintel.naive "What does error E-417 mean?"

It works better than you would expect. Every later step of this project exists because of something it gets wrong.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from dotenv import load_dotenv
from fastembed import TextEmbedding
from pypdf import PdfReader

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "samples" / "halvern"

PROMPT = """Answer only from the numbered sources, and cite them like [1].
If the answer is not in the sources, say that you could not find it."""


@dataclass
class Chunk:
    document: str
    page: int
    text: str


def read(folder: Path) -> list[Chunk]:
    """One entry per page."""
    pages = []
    for file in sorted(folder.glob("*.pdf")):
        for n, page in enumerate(PdfReader(file).pages, start=1):
            text = page.extract_text()
            if text.strip():              # a scan has no text: it disappears here
                pages.append(Chunk(file.name, n, text))
    return pages


def cut(pages: list[Chunk], size: int = 500, overlap: int = 50) -> list[Chunk]:
    """Every 500 characters, wherever that falls: in the middle of a table, or in the middle of a word."""
    chunks = []
    for p in pages:
        for i in range(0, len(p.text), size - overlap):
            chunks.append(Chunk(p.document, p.page, p.text[i:i + size]))
    return chunks


def closest(question: str, chunks: list[Chunk], k: int = 5) -> list[Chunk]:
    embedder = TextEmbedding("BAAI/bge-small-en-v1.5")
    vectors = np.array(list(embedder.embed([c.text for c in chunks])))
    query = next(iter(embedder.query_embed(question)))
    return [chunks[i] for i in np.argsort(-(vectors @ query))[:k]]


def ask(question: str) -> str:
    found = closest(question, cut(read(SAMPLES)))
    labels = [f"[{n}] {c.document}, page {c.page}" for n, c in enumerate(found, 1)]
    sources = "\n\n".join(f"{x}\n{c.text}" for x, c in zip(labels, found, strict=True))
    model = os.environ.get("MODEL", "offline")
    if model == "offline":
        return f"(no model set, only sources)\n\n{sources}"

    from langchain.chat_models import init_chat_model

    messages = [("system", PROMPT),
                ("human", f"{sources}\n\nQuestion: {question}")]
    answer = init_chat_model(model).invoke(messages).text
    return answer + "\n\n" + "\n".join(labels)


if __name__ == "__main__":
    load_dotenv()
    print(ask(" ".join(sys.argv[1:]) or "What does error E-417 mean?"))
