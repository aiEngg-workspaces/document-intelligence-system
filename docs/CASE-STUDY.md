# The question, from beginning to end

> **"Design a system that reads a company's documents and answers questions about them."**

This page follows one interview question all the way: what to ask, what to draw, what to decide, and what to say when the interviewer pushes back. Everything drawn here is built in this repository, so every claim can be run.

**The six steps**, used in this order: ask → size → draw → go deep → break it → prove it.

---

## 1. Ask before you draw

The question is vague on purpose. Five questions turn it into a problem you can solve:

| Ask | Why it changes the design | Our answer |
|---|---|---|
| What documents? Clean PDFs or scans? | Scans need OCR. Tables need layout. | Contracts, invoices, policies, manuals. Some are scans. |
| Is this search, or do people act on the answers? | Paying a wrong invoice costs money. Acting needs checks and a person. | Finance teams act on it. |
| One company or many? | Many means isolation is the first requirement, not a feature. | Many. |
| How fresh? | "Seconds" and "tomorrow" are different systems. | Searchable within two minutes. |
| What happens when it does not know? | A guess is worse than silence here. | It must say so. |

**Functional requirements**
1. Upload documents. See when they are ready.
2. Know what each document is, and read its fields.
3. Ask a question. Get an answer with the page it came from.
4. Ask questions that need several documents, or a calculation.
5. Propose an action. A person decides.

**Non-functional requirements**, with numbers, because "fast" is not a requirement:

| Quality | Target |
|---|---|
| Isolation | One company never sees another's data. Zero exceptions. |
| Trust | Every answer has a source, or says it does not know. |
| Speed | First words within 2 seconds. A document is ready within 2 minutes. |
| Failure | No document is ever lost. A failed one says why. |
| Cost | We can say what one document and one question cost. |

**Out of scope, said out loud:** editing documents, languages other than English, handwriting.

## 2. Size it

Say your assumptions, then round. The point is not the number. The point is which part of the design the number breaks.

| | Assumption | Result | What it tells us |
|---|---|---|---|
| Documents | 100 companies × 1,000 a day | 100,000 a day, about 1.2 a second | A queue, because they arrive in bursts at month end |
| Peak | 10 times the average | 12 documents a second | At 6 seconds each, about 70 workers. They must scale on their own. |
| Questions | 5,000 people × 10 a day | 50,000 a day, 6 a second at peak | Small. The web tier is not the hard part. |
| Chunks | 2 pages each, 3 chunks a page, one year | 220 million | One Postgres is not enough for this. See section 6. |
| Model cost | $0.0002 per document, $0.0002 per question (measured in this repo) | about $30 a day | Cheap, as long as nobody calls the model in a loop |

## 3. Draw the simplest thing that works

```mermaid
flowchart LR
    U([User]) --> A[Web app]
    A --> P[Read PDF]
    P --> C[Cut into chunks]
    C --> E[Embed]
    E --> V[(Vectors)]
    A -->|question| V
    V -->|5 closest chunks| M[Language model]
    M -->|answer| U
```

This is naive RAG, and it is branch `01`. It really does work: on our 15 sample documents it answers 90% of the test questions. **Now break it.** Each problem below adds exactly one idea.

| What breaks | What we add | Branch |
|---|---|---|
| Someone uploads 500 files and the page times out | Storage, a queue, workers | `02-documents` |
| A scan has no text, a chart is skipped in silence, and nobody notices a wrong total | OCR, a reader that can see, extraction, rules, human review | `02-documents` |
| It answers with the wrong supplier's terms | Hybrid search, re-ranking, context, links | `03-search` |
| "How much did we spend?" is not written on any page | SQL, tools, an agent, approval | `04-agents` |
| Nobody can say whether it is right, or safe | A golden set, traces in Langfuse, isolation, budgets | `04-agents` |
| It runs on a laptop | One piece moves to AWS in every step, and the program itself in the last one | `05-cloud` |

## 4. The full design

```mermaid
flowchart TB
    subgraph write [Getting documents in]
        direction LR
        U1([Browser]) -->|1 ask for a link| API
        U1 -->|2 upload the file| S[(Object storage)]
        S -->|3 file arrived| Q[[Queue]]
        Q --> W[Worker]
        W --> P1[Parse] --> P2[Understand] --> P3[Chunk] --> P4[Embed] --> P5[Save]
        Q -.->|after 3 failures| DLQ[[Failed]]
    end
    subgraph read [Getting answers out]
        direction LR
        U2([Browser]) --> G[Sign-in, rate limit, budget] --> CA{Seen before?}
        CA -->|yes| AN[Answer]
        CA -->|no| R{Router}
        R -->|one fact| RAG[Search → re-rank → answer] --> CH[Check citations and numbers] --> AN
        R -->|several facts| AG[Agent with six tools] --> CH
        AG -.->|wants to act| H[Person approves]
    end
    P5 --> DB[(Postgres: text, vectors, fields, links)]
    RAG --> DB
    AG --> DB
    P2 --> GW[Model gateway]
    RAG --> GW
    AG --> GW
```

Two halves that never wait for each other. The left half is slow and must not lose anything. The right half is fast and must not make anything up. Splitting them is the most important decision in the design.

More detail: [HLD](HLD.md) for the boxes, [LLD](LLD.md) for the code inside them.

## 5. Go deep where it is hard

An interviewer will pick one or two of these. Know the first sentence of each.

**How do you read a document?** Text layer first, because it is exact and free. OCR only for pages without text. Keep headings, tables and page numbers, because search and citations need them later. Then classify, extract into a schema, and check with rules.

**How sure are you that a field is right?** Do not ask the model. It is a poor judge of itself: in one 2026 study, a vision model's own confidence could safely clear at most 7% of fields, while signals from outside the model cleared 49 to 72% ([arXiv 2609.20110](https://arxiv.org/abs/2609.20110)). We test something we can check: is this exact value printed on the page? And does the arithmetic work?

**Why did search return the wrong contract?** Because "either party may terminate with 60 days' notice" does not say whose contract it is. Put that on the chunk. Then search by meaning and by words, and let a second model re-read the best twenty. Measured on this repo's 44 look-alike contracts, the right page is in the top five 55% of the time with naive search and 98% with all of it. See [the RAG family](RAG-TYPES.md).

**When do you need an agent?** When the answer is not on a page: it must be counted, compared or done. An agent is a loop around a model, so it needs a limit. It can propose an action, and it can never perform one.

**How do you keep companies apart?** In the database, not in the prompt and not in the `WHERE` clause. Row-level security makes Postgres refuse. The most dangerous moment is when a model writes SQL: `select set_config('app.tenant_id', 'other', true)` is a valid `SELECT`, and it turns the wall off. So we parse the query and allow only functions we know.

## 6. Break it at scale

| At | This breaks first | Do this |
|---|---|---|
| Month end, 10× uploads | The queue grows. Nothing is lost, but people wait | More workers. Give each company a fair share, so that one cannot fill the queue for all |
| 10× questions | Model rate limits | Cache repeated questions, a second provider as fallback, ask for higher limits early |
| 10 million chunks | Index memory and rebuild time | Partition by company, use half-precision vectors |
| 200 million chunks | One database | Move vectors out: OpenSearch, or S3 Vectors for the quiet companies. Fields and permissions stay in Postgres |
| A better embedding model | Old and new vectors cannot be compared | Build a second index next to the first, compare them on the golden set, then switch |
| A customer in Europe | The law | One full stack per region. Documents never leave it |

## 7. Prove it

Two numbers, never one: did search find the right page, and was the answer right? If only the second is low, the prompt or the model is the problem. If the first is low, no prompt can help.

Our 39 questions, 15 documents, one run with a small model (`gpt-6-luna`), 24 December 2026:

| Strategy | Right answers | Right page found | First right page (MRR) | Typical time | Per 1,000 questions |
|---|---|---|---|---|---|
| Naive | 90% | 95% | 0.78 | 0.9 s | $0.10 |
| Hybrid | 90% | 97% | 0.84 | 0.8 s | $0.09 |
| Hybrid + re-ranking | 95% | 100% | 0.98 | 1.6 s | $0.09 |
| Multi-query | 92% | 100% | 0.98 | 2.9 s | $0.13 |
| HyDE | 90% | 97% | 0.95 | 2.5 s | $0.12 |
| Advanced (filters + linked amendments) | 92% | 100% | 1.00 | 1.5 s | $0.09 |
| Corrective | 92% | 100% | 1.00 | 2.3 s | $0.20 |
| Long context (no search) | 100% | reads all | – | 0.8 s | $0.95 |
| **Router: search, SQL or agent** | 100% | – | – | 1.9 s | $0.16 |

Read it like an engineer, not like a salesperson:
- **On a small library, naive RAG is almost as good.** If you have 15 documents, stop there.
- **No search can count.** Asked how many invoices are dated November 2026, the search strategies said one or two. It is three. Reading everything (long context) can get it right while everything fits, at ten times the price. The router sends the question to SQL, which counts 3 invoices or 3 million.
- **Read the failures before you believe the score.** The last "wrong" answer of the router said "VP of Finance". Our answer key said "VP Finance". The answer was right and the key was wrong, so we fixed the key and scored every strategy again with it. Without reading the failure, we would have "improved" a prompt that had nothing wrong with it.
- **39 questions is a small test.** One question is worth 2.6 points, so 90% and 92% are the same result. We ran it three times, and every row moved by one question at most.
- **We fixed bugs that these questions found.** So the score of the router is kinder than it would be on questions nobody has seen. Before you trust a number like this at work, keep a second set of questions that you never look at while you build.

## 8. Say it in 45 minutes

| Minutes | Do | Say |
|---|---|---|
| 0–6 | Ask and write down requirements | "People act on these answers, so being wrong is worse than being slow." |
| 6–10 | Size it | "Ingestion is bursty and slow, questions are few and fast. So I will separate them." |
| 10–20 | Draw both halves | "Uploads go straight to storage. The API never touches a large file." |
| 20–32 | Go deep on two parts | "I will take retrieval and isolation, unless you prefer something else." |
| 32–40 | Break it | "The first thing that fails at ten times the load is…" |
| 40–45 | Prove it and close | "I would not ship a change that lowers recall. Here is how I would know." |

Questions you will get, with answers: [INTERVIEW.md](INTERVIEW.md).
