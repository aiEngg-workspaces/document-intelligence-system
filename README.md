<p align="center"><a href="https://learn.krishnaikacademy.com/web/checkout/6ace58af14ccec3b480b1a24"><img src="docs/assets/ai-system-design-bootcamp.jpg" alt="Complete AI System Design And Infrastructure Bootcamp" width="480"></a></p>

> ### 🚀 Complete AI System Design And Infrastructure Bootcamp · Krish Naik Academy
> Build, deploy and scale production-ready AI systems, from architecture to cloud.
>
> - **Mentors:** Mayank Aggarwal and Sourangshu Paul
> - **Starts:** 10 January 2027 · Saturdays and Sundays, 8–11 pm IST · live online + recordings
> - **Program:** 6.5 months (28 weeks) · 56 live sessions · 4 core modules + 6 production projects · intermediate to advanced
> - **You'll learn:** spec-driven AI development, AI coding agents, multi-agent systems with MCP and A2A, inference engineering (vLLM, SGLang, quantization, caching), AI infrastructure on AWS, GCP and Azure with Docker, Kubernetes and Terraform, and production RAG, voice AI, observability, security and evaluation
>
> **[Enroll here](https://learn.krishnaikacademy.com/web/checkout/6ace58af14ccec3b480b1a24)** and use the coupon code **`Mayank`** for an extra **15% off**.
>
> 📺 Like this project? **[Subscribe to my YouTube channel](https://www.youtube.com/@tech.mayankagg)** for more AI system design, agents and Claude Code tutorials.

---

# Document Intelligence System

**One system design question, from the first sentence to a running system on AWS.**

> "Design a system that reads a company's documents and answers questions about them."

Companies like Adobe, Teradata, American Express and Google have asked this in interviews ([sources](docs/INTERVIEW.md)), and companies like Uber and Harvey run it in production. Here you design it, build it, break it, measure it and ship it, one branch at a time.

```mermaid
flowchart LR
    U([Upload]) --> Q[[Queue]] --> W[Understand<br/>read · extract · check] --> D[(Postgres<br/>text · vectors · fields)]
    A([Ask]) --> R{Router}
    R -->|one fact| S[Search and answer] --> D
    R -->|several steps| G[Agent with tools] --> D
    S & G --> C[Check the sources] --> O([Answer])
    G -.->|wants to act| H([A person decides])
```

**What it does:** you drop in contracts, invoices, policies and manuals, even scans. It knows what each one is, reads the fields, and notices when a total is wrong. Then you ask. "Is this invoice billed at the contract price?" It finds the invoice, the contract *and* the amendment that changed the price, does the arithmetic, shows its sources, and asks a person before anything happens.

---

## Start in five minutes

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), Docker and [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html). No API key: it runs offline until you add one.

```bash
git clone https://github.com/mayank953/document-intelligence-system && cd document-intelligence-system
```

```bash
uv sync --all-extras && cp .env.example .env && docker compose up -d --wait
```

```bash
uv run docintel migrate && uv run docintel load && uv run docintel serve
```

Open **http://localhost:8000** and ask: *Dispute invoice INV-2098 if it is overcharged.*

For real answers, set `MODEL` and one key in `.env`. Everything in this repository was tested with a model that costs $0.10 per million tokens. All the experiments together cost less than a dollar.

---

## Five steps, five questions

Each step answers one question, and the answer breaks somewhere. That is the next step. And after each step, one more piece lives in the cloud.

| Branch | The question | What it adds | In the cloud | Guide |
|---|---|---|---|---|
| `01-naive-rag` | 15 PDFs, one question. What is the least you can build? | RAG in one file | nothing | [read](docs/steps/01-naive-rag.md) |
| `02-documents` | 500 files at nine in the morning: photos, charts, a wrong total. What happens? | A queue, workers, OCR, chart reading with LlamaParse, rules, a review screen | files and queue: S3, SQS | [read](docs/steps/02-documents.md) |
| `03-search` | Why did it answer with the wrong supplier's contract? | Eight kinds of search, compared | the database: Aurora | [read](docs/steps/03-search.md) |
| `04-agents` | "How much did we spend?" is not written on any page. And is the new version better? | SQL, an agent, approval, a golden set, Langfuse | traces and scores: Langfuse | [read](docs/steps/04-agents.md) |
| `05-cloud` (= `main`) | Nobody uses it on Sunday. What does Sunday cost? | The program itself, for about a cent a day | everything | [read](docs/steps/05-cloud.md) |

Every guide has the same parts: the question, how it works, try it, **move it to the cloud**, and **in the interview** with sample answers.

```bash
git checkout 01-naive-rag && uv sync --all-extras
```

The difference between two branches is the lesson: `git diff origin/02-documents origin/03-search --stat`

---

## What we measured

**Search as the library grows.** Is the right page among the first five? The code stays the same and only the number of look-alike documents changes.

| Strategy | 4 contracts | 44 contracts and 246 invoices | Real contracts from public filings |
|---|---|---|---|
| Naive | 75% (first place 50%) | 55% (first place 34%) | 30% (first place 4%) |
| Hybrid | 100% (first place 88%) | 70% (first place 59%) | 83% (first place 13%) |
| Hybrid + re-ranking | 100% (first place 88%) | 91% (first place 64%) | 91% (first place 70%) |
| Advanced (filters + linked amendments) | 100% (first place 88%) | 98% (first place 64%) | 91% (first place 70%) |

**Answers.** 39 questions with known answers, 15 documents, one run with a small model on 24 December 2026.

| Strategy | Right answers | Right page found | Typical time | Per 1,000 questions |
|---|---|---|---|---|
| Naive | 90% | 95% | 0.9 s | $0.10 |
| Hybrid | 90% | 97% | 0.8 s | $0.09 |
| Hybrid + re-ranking | 95% | 100% | 1.6 s | $0.09 |
| Advanced (filters + linked amendments) | 92% | 100% | 1.5 s | $0.09 |
| Long context (no search) | 100% | reads all | 0.8 s | $0.95 |
| **Router: search, SQL or agent** | 100% | – | 1.9 s | $0.16 |

Naive RAG looks fine in a demo and falls apart when the library fills up with documents that look alike. And no kind of search can count, so the router sends those questions to SQL. How to read these numbers, and what they do *not* prove: [the case study](docs/CASE-STUDY.md#7-prove-it).

---

## Read

| If you want to | Read |
|---|---|
| Follow the whole design, from requirements to scaling | **[The case study](docs/CASE-STUDY.md)** |
| Understand every type of RAG, with a lesson for each | **[The RAG family](docs/RAG-TYPES.md)** and [`learn/`](learn) |
| See the boxes, the flows and what happens when one fails | [High-level design](docs/HLD.md) |
| See the classes, the states and the data | [Low-level design](docs/LLD.md) |
| Know why we chose this and not that | [Decisions](docs/DECISIONS.md) |
| Prepare for the interview | [Interview guide](docs/INTERVIEW.md) |
| Run it on AWS, or remove it again | [AWS guide](docs/AWS.md) |

**Thirteen lessons**, one short file each, no Docker needed:

```bash
cd learn && uv run python 09_graph_rag.py
```

---

## The documents

| Pack | What is in it | Load it |
|---|---|---|
| **core** | 16 files, and two in `extra/` to upload yourself: a delivery note with a hidden trap, and a report whose numbers are only in a chart. Each was made to break something: look-alike contracts, an amendment, an old policy, a scan, a wrong total, an over-billed invoice, a hidden prompt injection, a second company with secret prices | `docintel load` |
| **library** | 40 suppliers in three house styles, 240 invoices, 12 of them scanned. 18 have a wrong total and 11 charge more than the contract | `scripts/make_library.py`, then `docintel load library` |
| **real** | 24 real contracts from public US filings, with answers written by lawyers | `scripts/get_real_contracts.py`, then `docintel load real` |

The first two are fictional. The third comes from [CUAD](https://www.atticusprojectai.org/cuad) by The Atticus Project, licence CC BY 4.0.

## Where things are

```
src/docintel/
  naive.py          step 1, in one file
  domain.py         the words of the business: documents, chunks, answers
  ports.py          what the core needs from the outside
  adapters/         laptop and cloud versions of each port: S3, SQS, LlamaParse
  ingestion/        parse → understand → chunk → link → save, and the worker
  retrieval/        eight ways to search
  answering/        answers with sources, and the checks after the model
  agents/           the router, the loop, the tools, safe SQL
  models/           one gateway for every model call
  platform/         sign-in, limits, budget, cache, traces, Langfuse
  evals/            the golden set and the scoreboard
  container.py      the only file that chooses adapters
infra/              Terraform, one file for each step, deploy and destroy
monitoring/         your own Langfuse, with one command
learn/              13 lessons
```

```bash
uv run pytest
```

144 tests, about 25 seconds, no paid model. They need the database from `docker compose`.

## Not included, on purpose

A real sign-in (use Cognito or your company's), sending the dispute after approval, documents in other languages, and handwriting. [The AWS guide](docs/AWS.md#moving-from-this-to-a-big-company) says what to swap before real customers use it.

[MIT licence](LICENSE) for the code. The real contracts keep their own licence, CC BY 4.0.
