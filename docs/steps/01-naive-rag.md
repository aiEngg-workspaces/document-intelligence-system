# 01 · The simplest thing that could work

> **The question:** a colleague has 15 PDFs and one question. What is the least you can build?
> **In the cloud after this step:** nothing. One file on your laptop.

## What we add

`src/docintel/naive.py`, about 60 lines. No database, no server.

```mermaid
flowchart LR
    P[PDFs] --> T[Text] --> C[Pieces of 500 characters] --> E[Numbers, in memory]
    Q([Question]) --> E --> F[5 closest] --> M[Model] --> A([Answer with sources])
```

## How it works

Think of an open-book exam. You do not learn the book by heart. You find the right page, and then you answer from it. **RAG** is the same in three words: *retrieval* (find the page), *augmented* (put it next to the question), *generation* (write the answer).

1. **Cut.** The text is cut every 500 characters, wherever that falls. A model cannot read everything for every question, so we give it small pieces.
2. **Embed.** Each piece becomes a list of 384 numbers. Pieces that mean similar things get similar numbers. "Notice period" and "how long before we can leave" end up close to each other, although they share no word.
3. **Search.** The question becomes numbers in the same way. We take the five closest pieces.
4. **Answer.** The model sees the question and those five pieces, and nothing else. It is told to cite them, and to say so when the answer is not there.

## Try it

```bash
uv run python -m docintel.naive "What does error E-417 mean?"
```

```bash
uv run python -m docintel.naive "Which supplier has billed us the most?"
```

With a real model in `.env`, the first answer is right. (Without one you see only the sources it found.) The second one cannot work: it sees 5 pieces of 65, and the answer needs all six invoices. Sometimes the model admits it, and sometimes it names a supplier with full confidence.

**Read in this order:** `read`, `cut`, `ask`. Then run the lessons `learn/01_naive_rag.py` and `learn/02_chunking.py`.

## In the interview

<details><summary><b>What is RAG, and why not just ask the model?</b></summary>

"The model has never seen our contracts, and it cannot tell me where it read something. So I search our documents first and give the model only the pages it needs. That gives me three things: answers about private data, a source for every sentence, and new documents without training anything. What I give up: if the search misses the page, the model cannot save the answer. So the quality of a RAG system is mostly the quality of its search."
</details>

<details><summary><b>When is this simple version enough?</b></summary>

"When the answer stands in one place, the documents do not look alike, and there are few of them. On our 15 documents this kind of search, inside the full system, answers 90% of the test questions, and I would ship that for a small internal tool. It breaks when we have to count, when two contracts share the same sentences, or when a page is a photo. I would rather show these failures than add ten parts before I need them."
</details>

<details><summary><b>Why pieces, and not whole documents?</b></summary>

"Two reasons. One vector for forty pages is an average of everything, so it is close to nothing. And I pay for every word the model reads. If the whole library is small, I would first try to put all of it into the prompt: on 15 documents that answered every question, for about ten times the price. It stops working when the library grows."
</details>

<details><summary><b>What does "close" mean for two vectors?</b></summary>

"It is the angle between them, the cosine similarity. Same direction means similar meaning. It is good at words that mean the same thing and bad at exact codes: E-417 and E-418 are very close for it. That is why I add keyword search later."
</details>

## What breaks next

| It cannot | Fixed in |
|---|---|
| Take 500 files at once. It even reads every PDF again for every question | [02 · Documents](02-documents.md) |
| See the scanned invoice, or the numbers in a chart | [02 · Documents](02-documents.md) |
| Keep contracts apart that look alike | [03 · Search](03-search.md) |
| Count, or act | [04 · Agents](04-agents.md) |
| Run while your laptop is closed | [05 · Cloud](05-cloud.md) |
