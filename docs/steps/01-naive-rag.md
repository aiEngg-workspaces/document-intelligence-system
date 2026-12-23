# 01 · The simplest thing that could work

**The question:** a colleague has 15 PDFs and one question. What is the least you can build?

**Added:** `src/docintel/naive.py`, about 60 lines. No database, no server.

```mermaid
flowchart LR
    P[PDFs] --> T[Text] --> C[Chunks of 500 characters] --> E[Embeddings in memory]
    Q([Question]) --> E --> F[5 closest] --> M[Model] --> A([Answer with sources])
```

**Try it**

```bash
uv run python -m docintel.naive "What does error E-417 mean?"
```

```bash
uv run python -m docintel.naive "Which supplier has billed us the most?"
```

The first answer is right. The second one cannot work: it sees only five chunks, and the answer needs all six invoices. Sometimes the model admits it, and sometimes it names a supplier with full confidence.

**Read in this order:** `read`, `cut`, `ask`. Then run lessons `learn/01_naive_rag.py` and `learn/02_chunking.py`.

**What it cannot do, and where we fix it**

| Problem | Fixed in |
|---|---|
| It reads every PDF again for every question | 02 |
| The scanned invoice is invisible | 03 |
| It mixes up contracts that look alike | 04 |
| It cannot count | 05 |
