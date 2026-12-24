# 03 · Finding the right page

> **The question:** all four contracts say "either party may terminate by giving at least … days' written notice". Why did it answer with the wrong one?
> **In the cloud after this step:** also the database (Aurora). The program still runs on your laptop.

## What we add

Pieces that know where they come from, search by meaning **and** by words, a second look at the results, links between documents, sources for every answer, and eight strategies you can compare.

```mermaid
flowchart LR
    Q([Question]) --> V[By meaning] & K[By words]
    V & K --> F[Join the two lists] --> R[Second look<br/>at the best 20] --> T[Top 5] --> L[+ amendments] --> A[Answer with sources] --> C[Check the numbers]
```

## How it works: five repairs, each for one failure

**1. "Whose contract is this?" → pieces with a name.** Cut at the headings, never through a table. Then put one line on top of every piece: *"Contract between Halvern Robotics and Calder Freight, effective 1 March 2025"*. Now four identical clauses are four different texts.

**2. "What does E-417 mean?" → two kinds of search.** Search by meaning finds "leave early" when the text says "terminate". But E-417 and E-418 look the same to it. Search by words is the opposite: perfect for codes, blind for synonyms. *Hybrid* means both.

How do you join two lists with different scores? You do not compare the scores. You compare the places: `1 / (60 + place)`, added up. This is called *reciprocal rank fusion*. A result that is good in both lists wins.

**3. "The right page is there, but in place 14." → a second look.** The first search is a recruiter who reads 10,000 CVs in a minute. The *re-ranker* is the manager who reads twenty of them carefully, together with the question. It is slower and better, so it only sees the best twenty.

**4. "But that price changed in July." → links.** An amendment changes a contract. When the contract is found, the advanced search brings the closest parts of its amendment, too. No search can do this alone, because the amendment does not have to look like the question.

**5. "Where does it say that?" → sources, checked by code.** The model writes `[2]`. Code checks that source 2 exists, and warns when a number in the answer (from 10 up) stands in no source. If the answer is not in the sources, the only allowed reply is "I could not find this in your documents."

## What it is worth

Is the right page among the first five? The code stays the same. From the first to the second column the library grows, with more questions. The third column is other documents and other questions.

| Strategy | 4 contracts | 44 contracts and 246 invoices | Real contracts |
|---|---|---|---|
| Naive | 75% | 55% | 30% |
| Hybrid | 100% | 70% | 83% |
| Hybrid + second look | 100% | 91% | 91% |
| Advanced (filters + linked amendments) | 100% | 98% | 91% |

**Naive looks fine in a demo and falls apart when the library fills up.** And we got it wrong once: our "advanced" search was worse than plain re-ranking, because it filtered by supplier, and a few suppliers had been read wrongly. The filter hid those contracts. Now the supplier filter only adds candidates. Policies that were replaced are still left out, on purpose.

All eight strategies, with a lesson for each: [RAG-TYPES.md](../RAG-TYPES.md).

## Try it

```bash
uv run docintel migrate && uv run docintel load --again && uv run docintel serve
```

On the Ask page, pick **naive**, hold Shift and also pick **advanced**. Then ask:

- What is the current notice period to end the Calder Freight contract?
- Will the company pay my speeding ticket?
- What is the salary of the chief executive? (It should say that it does not know.)

**A chart and a contract.** Upload `data/samples/extra/service-report-calder-q3-2026.pdf` with `FIGURES=model` (see [step 2](02-documents.md#part-two-reading-them)) and ask: *Did Calder Freight keep the agreed on-time rate in every month of the third quarter of 2026? If not, what are we entitled to?* The numbers are in a chart. The promise is in section 7 of a contract. Naive never finds it (0 of 12 tries). Advanced finds both, every time (20 of 20): 94.2% in September, below the agreed 97%, so a credit of 5% of that month's fees.

The search did not change for this. The chart became text when the document arrived, and since then it is a page like any other.

Now make it hard:

```bash
uv run python scripts/make_library.py && uv run docintel load library
```

The script that measured the table, `scripts/scale_test.py`, comes with branch `04-agents`.

## Move it to the cloud: the database

```mermaid
flowchart LR
    subgraph laptop [Your laptop]
        A[Web app] & W[Worker]
    end
    subgraph aws [AWS]
        S[(S3)] --> Q[[SQS]]
        D[(Aurora<br/>text · vectors · fields)]
    end
    Q --> W
    W -->|save| D
    A -->|search| D
```

Aurora is Postgres, so not one query changes. Only the address and the way we sign in.

**One decision first: who makes the vectors?** Vectors from two models cannot be compared, and the column has a fixed width. Your laptop used a free local model with 384 numbers. The small image of step 5 does not contain that model. So choose now what you will keep, and use the same one when you deploy:

```bash
printf 'EMBEDDER=openai\nEMBED_DIM=512\n' >> .env
```

You can also stay with the free one for now. Then you delete the database before step 5 and load the documents again.

```bash
infra/database.sh create && infra/database.sh settings >> .env
```

```bash
uv run docintel migrate && uv run docintel load
```

- **No password.** The program asks AWS for a token that lives 15 minutes. There is nothing to store, so there is nothing to leak.
- **It sleeps.** After five quiet minutes it costs nothing but storage. (An open Library page asks every 1.5 seconds and keeps it awake. So does the queue, if you left it in Postgres.) The price: the first question after a pause waits about 20 seconds. We measured 21.9 in one try.
- **It starts empty.** You load the documents again. What people corrected before stays in the old database, so do this step early.
- **Why not on the first day?** Because on a laptop you can break it, drop it and fill it again in a minute. Move the database when a second person needs the data.
- **Remove it:** `infra/database.sh delete`

## In the interview

<details><summary><b>How do you choose the chunk size?</b></summary>

"I do not start with a size. I start with the structure: one section, one piece, and never cut a table. The size is only a limit for long sections. Then I would measure two or three limits on my test questions and keep the best. And I put one line on top of each piece that says which document it is from. It costs a few words, and it makes four identical clauses different. What I give up: every document type needs its own good first line."
</details>

<details><summary><b>Why hybrid search? Are embeddings not enough?</b></summary>

"Embeddings find meaning and lose exact codes. Invoice numbers, error codes and names need keyword search. On 24 real contracts, naive RAG had the right page in the top five 30% of the time. With better pieces and both searches it was 83%. I say both reasons, because we changed both. The price is a second index and a second query, and both live in the same Postgres."
</details>

<details><summary><b>What does re-ranking do that search does not?</b></summary>

"Search compares two vectors that were made separately, so it never sees the question and the text together. A re-ranker reads both at once. On the real contracts the right page was in first place 13% of the time before, and 70% after. It is too slow for the whole library, so it only sees the best twenty."
</details>

<details><summary><b>pgvector or a dedicated vector database?</b></summary>

"pgvector, as long as the index fits comfortably into one Postgres. I get permissions, transactions and joins for free, and a document's text, fields and vectors change together. I give up very large scale and true BM25. I would move at some tens of millions of pieces, or when the scoreboard shows that keyword search is the weak spot."
</details>

<details><summary><b>Search found the right page, but the answer is wrong. Where do you look?</b></summary>

"First I look at the trace: was the page really in the prompt, and in which place? If it was, the problem is the prompt or the model. If it was not, no prompt can help. That is why I always measure two numbers: did search find the page, and was the answer right."
</details>

<details><summary><b>How do you reduce hallucination?</b></summary>

"Four things, cheapest first. Better search, because most wrong answers begin with a missing page. An honest way out: 'say that you could not find it'. Sources that code verifies. And a check that warns when a number in the answer appears in no source. I say reduce, because none of these removes it."
</details>

<details><summary><b>How do you stop one company from seeing another's data?</b></summary>

"In the database, with row-level security. After sign-in, the server sets the company for each transaction, never the browser and never the model. If somebody forgets a WHERE, the query returns too little, never too much. A test asks for the other company's price through every kind of search."
</details>

## What breaks next

"How many invoices came in November?" No page contains that sentence, so no search can find it. That is [04 · Agents](04-agents.md).

**Read in this order:** `retrieval/search.py` → `retrieval/strategies.py` → `answering/answerer.py` → `answering/checks.py`.
