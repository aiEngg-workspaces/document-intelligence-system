# The RAG family

RAG means: find the right text, put it in the prompt, answer only from it. Every type below changes how we *find*. Each was invented because a question failed, so that is how to remember them.

Each type has a **lesson** (one short file you can run without Docker) and, where it earned its place, **real code** in the system.

```mermaid
flowchart LR
    N[Naive] -->|exact codes missed| H[Hybrid]
    H -->|right page ranked 8th| RR[Re-rank]
    RR -->|chunk does not say whose it is| CX[Contextual]
    CX -->|chunk too small to be safe| PC[Parent-child]
    RR -->|strange wording| MQ[Multi-query / HyDE]
    RR -->|search failed and nobody noticed| CR[Corrective]
    CX -->|another document changed the answer| G[Graph]
    CR -->|answer needs several steps| A[Agentic]
    A -->|answer must be added up| S[SQL]
    N -->|the page is a picture| M[Multimodal]
    N -->|only 30 pages| L[Long context: no RAG]
```

| Type | The question that fails without it | How it works | When not to use it | Lesson | In the system |
|---|---|---|---|---|---|
| **Naive** | – | Cut, embed, take the nearest five | More than a few look-alike documents | [01](../learn/01_naive_rag.py) | `Retriever.naive` |
| **Better chunks** | "What do I do about E-417?" when the table row was cut in half | Cut at headings, never inside a table | – | [02](../learn/02_chunking.py) | `ingestion/chunk.py` |
| **Hybrid** | "Which fault mentions 4.5?" | Search by meaning and by words, fuse by position (RRF) | Rarely a bad idea | [03](../learn/03_hybrid_search.py) | `Retriever.hybrid` |
| **Re-rank** | "Who signs off a bill of thirty thousand dollars?" | A second model reads the question and each candidate together | Every millisecond counts | [04](../learn/04_rerank.py) | `Retriever.rerank` |
| **Contextual** | "How much notice for Brightwell?" when the clause says only "either party" | Every chunk starts with a line that says what it is about | – | [05](../learn/05_contextual_chunks.py) | `understand.describe` |
| **Parent-child** | "Can we leave with 60 days' notice?" when the exception is one sentence later | Search small pieces, answer from the whole section | Short documents | [06](../learn/06_parent_child.py) | Not used: our chunks are already whole sections |
| **Multi-query** | Questions in unusual words | Ask in several ways, fuse the results | You already re-rank. One study found it often adds nothing ([2603.02153](https://arxiv.org/abs/2603.02153)) | [07](../learn/07_multi_query_and_hyde.py) | `Retriever.multi_query` |
| **HyDE** | Question and document share no words | Write a pretend answer, search for text like it | Codes, ids, exact numbers | [07](../learn/07_multi_query_and_hyde.py) | `Retriever.hyde` |
| **Corrective** | Search failed, and the answer is wrong with full confidence | Grade the results. Weak? Rewrite and search again, or say "I don't know" | Simple questions: it costs an extra model call every time | [08](../learn/08_corrective_rag.py) | `Retriever.corrective` |
| **Graph** | "What is the notice period?" when an amendment changed it | Follow links between documents | Nothing links to anything | [09](../learn/09_graph_rag.py) | `ingestion/link.py`, `Retriever.advanced` |
| **SQL** | "Who billed us the most?" | Extract fields once, store as rows, query the rows | Open questions about text | [10](../learn/10_sql_rag.py) | `agents/sql.py` |
| **Agentic** | "Is this invoice right, and who approves it?" | The model decides what to look up, step by step | One search would do. It is slower and harder to test | [11](../learn/11_agentic_rag.py) | `agents/graph.py` |
| **Multimodal** | The page is a scan, or the numbers are only in a chart | OCR, a model that can see, LlamaParse, or embeddings of page images | Pages that already have text | [12](../learn/12_multimodal_rag.py) | `ingestion/parse.py` finds pictures, `adapters/vision.py` reads them |
| **Long context** | – | Skip search, send everything | The library is large or changes often | [13](../learn/13_long_context.py) | `Retriever.long_context` |

**Also worth knowing:** Self-RAG trains the model itself to decide when to search and to criticise its own answer. It needs fine-tuning, so with an API model you build corrective or agentic RAG instead ([paper](https://arxiv.org/abs/2310.11511)).

## Our numbers

Is the right page among the first five? Search only, no language model, so anyone can repeat it: `uv run python scripts/scale_test.py`

| Strategy | 4 contracts | 44 contracts and 246 invoices | Real contracts from public filings |
|---|---|---|---|
| Naive | 75% (first place 50%) | 55% (first place 34%) | 30% (first place 4%) |
| Hybrid | 100% (first place 88%) | 70% (first place 59%) | 83% (first place 13%) |
| Hybrid + re-ranking | 100% (first place 88%) | 91% (first place 64%) | 91% (first place 70%) |
| Advanced (filters + linked amendments) | 100% (first place 88%) | 98% (first place 64%) | 91% (first place 70%) |

Three things to notice:

1. **Naive RAG looks fine in a demo.** Its problems start when the library fills up with documents that look alike, which is what real companies have.
2. **Hybrid finds it, re-ranking puts it on top.** On real contracts, hybrid search had the right page in the top five 83% of the time, but in first place only 13%. Re-ranking moved that to 70%.
3. **Our "advanced" strategy was once worse than plain re-ranking (48% against 66% in first place).** It filtered by supplier, and a few contracts had the wrong supplier stored, so the filter hid them. Now the filter only adds candidates and never removes any. We found it because we measured.

**A better re-ranker, for a price.** The table uses a small free model that runs on a laptop (about 0.2 to 0.7 seconds). We also asked the language model to do the re-ranking (`RERANKER=llm`). On the real contracts the right page then came first 96 to 100% of the time instead of 70%. It adds about a second and a few thousandths of a cent per question. On AWS we use it, because the small model would make the Lambda image much bigger and its start slower.

## Published numbers, for comparison

| Claim | Number | Source |
|---|---|---|
| Context on every chunk | Failed searches 5.7% → 3.7%, → 2.9% with keyword search, → 1.9% with re-ranking | [Anthropic](https://www.anthropic.com/engineering/contextual-retrieval) |
| Hybrid with re-ranking | NDCG@3: vector 43.8, hybrid 48.4, re-ranked 60.1 | [Microsoft, 2023](https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/azure-ai-search-outperforming-vector-search-with-hybrid-retrieval-and-ranking-ca/3929167) |
| Corrective RAG | PopQA accuracy 50.5 → 54.9 | [CRAG paper](https://arxiv.org/abs/2401.15884) |
| GraphRAG on broad questions | More complete answers in 72 to 83% of comparisons. Plain search was more direct | [Microsoft Research](https://arxiv.org/abs/2404.16130) |

## Which one should I choose?

```mermaid
flowchart TD
    A{Is the answer written on a page?} -->|no, it must be counted| SQL[SQL over extracted fields]
    A -->|no, it takes several steps| AG[Agent]
    A -->|yes| B{Under about 200 pages?}
    B -->|yes| LC[Long context. You are done]
    B -->|no| C[Hybrid + context + re-rank]
    C --> D{Do documents change each other?}
    D -->|yes| G[Add links]
    D -->|no| E{Is a wrong answer expensive?}
    E -->|yes| CO[Add a corrective check]
    E -->|no| F[Ship it, and measure]
```
