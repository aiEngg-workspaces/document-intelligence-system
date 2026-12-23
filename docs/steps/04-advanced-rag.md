# 04 · Finding the right page

**The question:** all four contracts say "either party may terminate with … days' notice". Why did it answer with the wrong one?

**Added:** chunks with context, hybrid search, re-ranking, links between documents, citations, and eight strategies you can compare.

```mermaid
flowchart LR
    Q([Question]) --> V[By meaning] & K[By words]
    V & K --> F[Fuse] --> R[Re-rank 20] --> T[Top 5] --> L[+ amendments] --> A[Answer with citations] --> C[Check the numbers]
```

**Set it up**

```bash
uv run docintel migrate && uv run docintel load --again && uv run docintel serve
```

**Try it:** on the Ask page, pick **naive**, hold Shift and also pick **advanced**. Then ask:

- What is the current notice period to end the Calder Freight contract?
- Will the company pay my speeding ticket?
- What is the salary of the chief executive? (It should say that it does not know.)

**Now make it hard**

```bash
uv run python scripts/make_library.py && uv run docintel load library && uv run python scripts/scale_test.py
```

**Read in this order:** `retrieval/search.py` → `retrieval/strategies.py` → `answering/answerer.py` → `answering/checks.py`. The theory with one lesson per type is in [RAG-TYPES.md](../RAG-TYPES.md).

**In an interview:** "How do you choose the chunk size?" "Why hybrid?" "Search found the right page, but the answer is wrong. Where do you look?"
