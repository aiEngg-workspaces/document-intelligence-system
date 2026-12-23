"""Hybrid search: meaning finds "oil" -> "grease". Exact words find the number 4.5. You need both.

The two searches give scores that cannot be compared, so we combine their positions: reciprocal rank fusion (RRF).
"""

import re

from kit import TEXTS, nearest, show


def by_words(question: str, k: int = 5) -> list[int]:
    """Count shared words. Real systems use BM25, which also gives rare words more weight."""
    wanted = set(re.findall(r"[\w-]+", question.lower())) - {"what", "does", "the", "is", "a", "we", "my", "will", "mean", "for", "of", "to", "how", "which"}
    scores = [len(wanted & set(re.findall(r"[\w-]+", t.lower()))) for t in TEXTS]
    return [i for i in sorted(range(len(TEXTS)), key=lambda i: -scores[i]) if scores[i]][:k]


def fuse(*lists: list[int], k: int = 60) -> list[int]:
    """A passage earns 1 / (60 + position) from every list it appears in."""
    points: dict[int, float] = {}
    for ranked in lists:
        for position, i in enumerate(ranked, start=1):
            points[i] = points.get(i, 0) + 1 / (k + position)
    return sorted(points, key=points.get, reverse=True)


for question, right in (("How often does the robot need oil?", 12), ("Which fault mentions 4.5?", 9)):
    meaning, exact = nearest(question, TEXTS, 5), by_words(question)
    show(f"{question}  [meaning only]", meaning[:3], marks=[right])
    show(f"{question}  [exact words only]", exact[:3], marks=[right])
    show(f"{question}  [fused]", fuse(meaning, exact)[:3], marks=[right])
