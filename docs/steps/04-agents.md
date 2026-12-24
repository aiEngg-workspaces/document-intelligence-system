# 04 · Questions that need work, and proof that it works

> **The question:** "How many invoices came in November?" No page contains that sentence. And after every change your manager asks: "Is the new version better?"
> **In the cloud after this step:** also the eyes. Traces and scores go to Langfuse. The program still runs on your laptop.

## What we add

A router, an agent with six tools, SQL written by a model and checked by code, approval by a person. Then the proof: 39 questions with known answers, a scoreboard, traces, Langfuse, a cache, a rate limit and a daily budget.

```mermaid
flowchart LR
    Q([Question]) --> R{Router}
    R -->|written on a page| L[Search and answer]
    R -->|several steps| T[Think] -->|use a tool| A[Act] --> T
    T --> C[Check the numbers]
    A -.->|wants to act| P[Waits for a person]
    L & C -.->|every step| F[(Traces and scores<br/>Langfuse)]
```

## Part one: the agent

**An agent is a model in a loop.** It thinks, uses a tool, looks at the result, and thinks again. That is all. It is powerful, slow, and harder to test, so most questions never get there.

1. **A router decides first.** "What is the hotel limit?" is one search. "Is this invoice billed correctly?" needs the invoice, the contract, the amendment and a calculation.
2. **Counting is SQL, not search.** Step 2 already turned every invoice into fields, so "how many" and "how much" are database questions. The model writes the query.
3. **A loop needs a limit in code.** After eight steps the tools are taken away, and it has to answer with what it has.
4. **The model proposes, a person decides.** There is no tool that performs an action. `propose_action` writes a row, and only a reviewer can approve or reject it.

**Would you let a model write SQL?** Only like this. The query is parsed into a tree. Allowed: one `SELECT`, four tables, known functions. Then it runs as a role that can only read, with three seconds. Why not a list of forbidden words? Because of this one:

```sql
select set_config('app.tenant_id', 'osterly', true), * from invoices
```

It is a `SELECT` on an allowed table, and it switches off the wall between two companies. No list of bad words would have it. A list of allowed things does not.

**Two bugs we made, because yours will look the same**

- **A price is only right for a time.** Our first SQL view knew the signed prices but not the amendments, so it accused an invoice that was correct. Now every price has a `valid_from` and a `valid_until`.
- **An empty result looks like an answer.** The user wrote "SM-40 servo motor", the invoice says "Servo motor SM-40", the query found nothing, and the agent said "not in your documents". Now the tool explains that nothing matched and what to try. Write tool results for the model, as you write error messages for people.

## Part two: the proof

**Two numbers, never one.** Did search find the right page? Was the answer right? If only the second is low, the prompt or the model is the problem. If the first is low, no prompt can help.

```bash
uv run docintel eval --strategies naive,advanced,auto
```

**Judge with code wherever code can judge.** "Does the answer contain 90 days?" needs no model. A model as a judge must itself be checked against people.

**Every limit exists because of a bill or a leak:** 20 questions a minute for each user name, one budget a day for everybody, and a cache that belongs to one company. (In this demo everybody signs in as "demo", so one company shares the 20.)

## Part three: Langfuse, so you can see it

The scoreboard says *that* something is wrong. A **trace** says *where*. It is the receipt of one question: every step, with its time, its tokens and its cost.

We already wrote traces to our own table. Why Langfuse as well?

| | Our own table | Langfuse |
|---|---|---|
| One slow question: where did the time go? | yes | yes, as a tree and a timeline |
| All questions with a wrong answer, next to their traces | no | yes: filter on the score |
| Cost by day, by user, by model | one number | charts |
| Two versions side by side | no | yes |
| Who has to run it | nobody | you, or their cloud |

**Connect it in two minutes.** Make a free account at https://cloud.langfuse.com, create a project and a key, and put three lines into `.env`:

```bash
LANGFUSE_BASE_URL=https://cloud.langfuse.com      # or https://us.cloud.langfuse.com, the region you chose
LANGFUSE_PUBLIC_KEY=...
LANGFUSE_SECRET_KEY=...
```

Restart the app, ask *Dispute invoice INV-2098 if it is overcharged.*, and open *Tracing* in your project. You see about 23 steps: the router, the agent thinking, each tool, and the search inside a tool. The number changes, because the agent chooses its own way.

**How it is connected.** `platform/tracing.py` is still the only thing the code knows. `platform/langfuse.py` follows along when there is a key. Four rules:

1. **Without a key, nothing is sent.** Tests and learners need no account.
2. **On your laptop it runs in the background,** so a slow Langfuse does not make an answer slow. On Lambda we wait until everything is sent. The words are on the screen by then, and the list of sources comes a moment later.
3. **We never send pages or prompts.** We send times, tokens, cost, the user, the company, what a tool was asked, the question and the answer. E-mail addresses, IBANs, card numbers and common phone numbers are taken out. That is a net with holes: an answer can still repeat a value from a contract.
4. **Every number belongs to a trace.** `grounded` for each answer, `correct` for each test question. On the page *Scores*, `name:correct value:<0.5` shows only the wrong ones. In our run with Langfuse the advanced search had two of 39 wrong, and both were sums. (In the saved run on the Quality page it is three: the same two, and the invoice with the wrong total.) The agent got them all right. That is why it exists.

## Move it to the cloud: the eyes

You just did. There is no server to run, and every laptop and every function on AWS can send to the same place.

Their free plan has 50,000 units a month and keeps 30 days. A unit is a trace, a step or a score. A simple question makes about 12 and the invoice question about 25, so that is roughly 2,000 to 4,000 questions a month.

**Ask before you do this at work:** may questions and answers about our contracts go to another company? If not, run your own. Langfuse is **open source** (MIT licence, except its enterprise folders), and it is the same code with another address. It needs six containers and about 2.2 GB of memory:

```bash
docker compose -f monitoring/docker-compose.yml up -d --wait
```

```bash
printf 'LANGFUSE_BASE_URL=http://localhost:3000\nLANGFUSE_PUBLIC_KEY=pk-lf-laptop\nLANGFUSE_SECRET_KEY=sk-lf-laptop\n' >> .env
```

## Try it

```bash
uv run docintel migrate && uv run docintel serve
```

With a real model in `.env`:

- How many invoices are dated in November 2026?
- Is invoice INV-2098 billed at the correct price per mile?
- Dispute invoice INV-2098 if it is overcharged. Then open **Review** and decide.
- With the big library loaded, as "Halvern Robotics, full library": Which invoices charge more than the contract price?

## In the interview

<details><summary><b>Workflow or agent?</b></summary>

"A workflow when I know the steps, an agent when the steps depend on what it finds. Here most questions are one search, so a router sends only the hard ones to the agent. An agent is slower and costs more, and I cannot promise which path it takes. So it must earn its place."
</details>

<details><summary><b>How do you stop an agent that runs in circles?</b></summary>

"In code, not in the prompt. After eight steps I take the tools away, so it has to answer. On top of that there is a daily budget that is checked before every model call. And I write tool results that help it: 'nothing matched, try one distinctive word' instead of an empty list. Most loops start with an answer the model did not understand."
</details>

<details><summary><b>Would you let a model write SQL?</b></summary>

"Yes, behind four walls. I parse the query and allow one SELECT, known tables and known functions. It runs as a read-only role, with a time limit, and row-level security still decides which rows exist. I allow a list of good things instead of forbidding bad ones, because there is always one bad thing I did not think of."
</details>

<details><summary><b>How do you know that the new version is better?</b></summary>

"I have 39 questions with known answers, and some of them have no answer on purpose. I measure search and answers separately, for each kind of question. The free part runs after every push and turns red when search falls below 90% or fields below 95%. And I am honest about the size: one question is worth 2.6 points, so 90% and 92% are the same result."
</details>

<details><summary><b>What do you monitor in production, and with what?</b></summary>

"Three layers. Is it alive: errors, time, the length of the queue. What does it cost: tokens and dollars for each question. Is it right: the share of 'not found', failed source checks, and corrections by people. Traces give me time, cost and the checks, and I send them to Langfuse, because there I can go from a bad score to the exact step that caused it. It is open source, so I can run it inside our own network."
</details>

<details><summary><b>Tracing sends private data around. How do you handle that?</b></summary>

"I decide what a trace may contain before I choose the tool. Names of steps, times and costs are harmless. Questions and answers are cleaned: e-mail addresses, card numbers and common phone numbers are replaced. I know that such a filter misses some. Pages and prompts are never sent, only how many pages were found. If even the question is too sensitive, I host the tool myself or keep only the numbers. What I give up: debugging is harder when I cannot see the text."
</details>

<details><summary><b>Can a cached answer leak data?</b></summary>

"A shared cache is a leak waiting to happen. So ours belongs to one company, by the same row-level security. The key contains the version of the library, so a new document makes old answers unreachable. And numbers must match exactly, because INV-2071 and INV-2098 look almost the same to an embedding."
</details>

## What breaks next

It is good, and we can prove it. And it stops when you close the laptop. That is [05 · Cloud](05-cloud.md).

**Read in this order:** `agents/graph.py` → `agents/tools.py` → `agents/sql.py` → `evals/run.py` → `platform/tracing.py` → `platform/langfuse.py` → `platform/guard.py` → `platform/cache.py`.
