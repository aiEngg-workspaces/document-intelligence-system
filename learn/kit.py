"""Shared by all lessons: a tiny library of 19 passages, a search by meaning, and one way to call a model.

Lessons run without Docker. Those that need a language model use MODEL from .env, and say so when there is none.
"""

import os
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")

# (document, page, text). The four termination clauses are word for word the same, except for the number.
LIBRARY = [
    ("Calder Freight contract", 2, "Either party may terminate this Agreement by giving at least 60 days' written notice."),
    ("Brightwell contract", 2, "Either party may terminate this Agreement by giving at least 90 days' written notice."),
    ("Tessaly contract", 2, "Either party may terminate this Agreement by giving at least 30 days' written notice."),
    ("Orrin contract", 2, "Either party may terminate this Agreement by giving at least 45 days' written notice."),
    ("Calder Freight amendment", 1, "From 1 July 2026 the notice period for termination changes from 60 days to 90 days."),
    ("Calder Freight contract", 1, "Road haulage, full truck: $2.40 per mile. Fuel surcharge: up to 12% of haulage."),
    ("Travel policy 2025", 1, "Hotel limit: $180 per night in a standard city, $260 in a high-cost city."),
    ("Travel policy 2026", 1, "Hotel limit: $220 per night in a standard city, $320 in a high-cost city."),
    ("Travel policy 2026", 2, "We do not reimburse traffic fines, spa services, or travel costs for family members."),
    ("Robot manual", 3, "E-412: gripper pressure below 4.5 bar. Check the air supply and the quick-release seal."),
    ("Robot manual", 3, "E-417: brake release failed on joint 1. Do not move the arm by hand. Call service."),
    ("Robot manual", 3, "E-407: encoder signal lost on joint 3. Reseat connector J3-B."),
    ("Robot manual", 2, "Grease all joints every 2,000 hours. Clean the fan filters every week."),
    ("Procurement policy", 1, "Invoices above $25,000 need approval from the VP Finance. Below $5,000, the team manager can approve."),
    ("Robot manual", 3, "E-401: controller lost contact with the teach pendant. Check the pendant cable."),
    ("Robot manual", 3, "E-404: joint 2 temperature above 85 C. Pause for 20 minutes and clean the fan filter."),
    ("Robot manual", 3, "E-409: emergency stop circuit open. Release every emergency stop, then press Reset."),
    ("Robot manual", 3, "E-415: payload heavier than the configured limit. Reduce the load."),
    ("Robot manual", 3, "E-418: firmware checksum mismatch. Reinstall firmware from the service USB drive."),
]
TEXTS = [text for _, _, text in LIBRARY]


@lru_cache
def _embedder():
    import logging

    logging.getLogger("huggingface_hub").setLevel(logging.ERROR)
    from fastembed import TextEmbedding

    return TextEmbedding("BAAI/bge-small-en-v1.5")


def embed(texts: list[str]) -> np.ndarray:
    """Each text becomes 384 numbers. Texts that mean similar things get similar numbers."""
    return np.array(list(_embedder().embed(texts)))


def nearest(question: str, texts: list[str], k: int = 3) -> list[int]:
    """Positions of the k texts closest in meaning. The vectors have length 1, so a dot product is the cosine similarity."""
    return list(np.argsort(-(embed(texts) @ embed([question])[0]))[:k])


def show(title: str, positions, texts=TEXTS, marks=()) -> None:
    print(f"\n{title}")
    for rank, i in enumerate(positions, start=1):
        print(f"  {rank}. {'>>' if i in marks else '  '} {LIBRARY[i][0]:26} p.{LIBRARY[i][1]}  {texts[i][:88]}")


def model(system: str, user: str, schema=None, image: bytes | None = None):
    """Ask the model in MODEL. Returns text, or an object when you pass a Pydantic schema. None when there is no model."""
    name = os.environ.get("MODEL", "offline")
    if name == "offline":
        return None
    import base64

    from langchain.chat_models import init_chat_model

    content = [{"type": "text", "text": user}]
    if image:
        content.append({"type": "image", "base64": base64.b64encode(image).decode(), "mime_type": "image/png"})
    chat = init_chat_model(name)
    chat = chat.with_structured_output(schema) if schema else chat
    out = chat.invoke([("system", system), ("human", content)])
    return out if schema else out.text


def need_model() -> None:
    if os.environ.get("MODEL", "offline") == "offline":
        sys.exit("This lesson needs a real model. Set MODEL and a key in .env, see .env.example")
