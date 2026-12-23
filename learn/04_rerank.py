"""Re-ranking: search quickly for 10, then read those 10 carefully.

Vector search compares two summaries that were made separately. A cross-encoder reads the question and the passage together.
It is far too slow for a million passages, and perfect for ten.
"""

import time

from fastembed.rerank.cross_encoder import TextCrossEncoder
from kit import TEXTS, nearest, show

question = "Who signs off a bill of thirty thousand dollars?"
shortlist = nearest(question, TEXTS, k=10)
show("Search alone", shortlist[:4], marks=[13])

encoder = TextCrossEncoder("Xenova/ms-marco-MiniLM-L-6-v2")
start = time.perf_counter()
scores = list(encoder.rerank(question, [TEXTS[i] for i in shortlist]))
ms = (time.perf_counter() - start) * 1000
ranked = [i for _, i in sorted(zip(scores, shortlist, strict=True), reverse=True)]
show(f"After re-ranking ({ms:.0f} ms for 10 passages)", ranked[:4], marks=[13])
