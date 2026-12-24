# The interview

## Who asks this question

These are candidates' own reports, read one by one in December 2026. One report means one candidate was asked. It does not tell you how often a company asks.

| Company | Role | What was asked | When | Source |
|---|---|---|---|---|
| Adobe | Senior backend, GenAI | Scalable Q&A over documents that enterprise users upload | Jun 2026 | [LeetCode](https://leetcode.com/discuss/post/8317558/) |
| Teradata | Senior AI engineer | A basic RAG system, then scale each part | Mar 2026 | [LeetCode](https://leetcode.com/discuss/post/7704844/) |
| Teradata | Cloud AI engineer | RAG over internal data, plus outside tools | Oct 2026 | [LeetCode](https://leetcode.com/discuss/post/8559932/) |
| American Express | Senior AI engineer | RAG over a corporate library, end to end | May 2026 | [Screna](https://screna.ai/experience/518bde68-3f34-4b1b-a689-73790359a832) |
| Google | AI infrastructure | Enterprise-level RAG | 2026 | [Aced](https://aced.io/experiences/google-ai-engineer-interview-b0ca64) |
| Acko | Software engineer | A document processing system: sync or async, queues, retries | Mar 2026 | [LeetCode](https://leetcode.com/discuss/post/7617272/) |
| JPMorgan | Software engineer 3 | Upload documents, check them with a slow outside service, store them, return a tracking link | Nov 2025 | [LeetCode](https://leetcode.com/discuss/post/7359766/) |
| Amazon (OpenSearch) | Low-level design round | A vector index with insert, update and delete, plus chunking and embedding | Oct 2026 | [LeetCode](https://leetcode.com/discuss/post/8617905/) |
| WriteSonic | Full stack | A user uploads a document to a ChatGPT-like app and asks about it | May 2025 | [LeetCode](https://leetcode.com/discuss/post/6766726/) |

Interview-prep sites also list it for OpenAI, Atlassian and Scale AI, but we could not trace those to a candidate.

## How real companies built it

| Company | What they did | What they report | Read it |
|---|---|---|---|
| Uber | Invoices: OCR, extraction with a model, business rules, a person checks next to the PDF | 90% overall accuracy, 70% less handling time | [Uber blog](https://www.uber.com/blog/advancing-invoice-document-processing-using-genai/) |
| Harvey | Legal documents: extract, embed and index are separate stages that survive a crash | From 0.94 to 24.8 million documents a week within a year | [Harvey blog](https://www.harvey.ai/blog/scaling-document-processing-across-harvey) |
| Alan | Insurance claims: OCR text and page image together beat either alone. Failed checks go to a person | 70% automated | [Alan on Medium](https://medium.com/alan/lessons-from-running-an-llm-document-processing-pipeline-in-production-33d87f99cdb1) |
| Dropbox | Dash: keyword search first, chunks cut at question time, then re-ranking | Under 2 seconds for over 95% of questions | [Dropbox blog](https://dropbox.tech/machine-learning/building-dash-rag-multi-step-ai-agents-business-users) |
| Notion | Vector search: only changed text is embedded again | Search spend down 60% | [Notion blog](https://www.notion.com/blog/two-years-of-vector-search-at-notion) |

Their numbers are their own. The shape is what matters: stages, rules, people and measurement appear in all of them.

## Questions for each step

Every step guide ends with the questions that belong to it, with answers you can say aloud:

| Step | You will be asked |
|---|---|
| [01 · Naive RAG](steps/01-naive-rag.md#in-the-interview) | What is RAG? When is it enough? Why pieces? |
| [02 · Documents](steps/02-documents.md#in-the-interview) | Why a queue? What if a worker dies? Charts and photos? How do you know a value is right? |
| [03 · Search](steps/03-search.md#in-the-interview) | Chunk size? Why hybrid? pgvector or a vector database? Isolation? |
| [04 · Agents](steps/04-agents.md#in-the-interview) | Workflow or agent? A model that writes SQL? How do you monitor it? |
| [05 · Cloud](steps/05-cloud.md#in-the-interview) | How do you move to the cloud? Lambda or containers? What does it cost? |

**A good answer has three parts:** what I do, why, and what I give up. The third one is what most candidates forget.

## The follow-up questions

Try to answer before you open one.

<details><summary><b>How do you choose the chunk size?</b></summary>

I do not start with a size. I start with the structure: one section, one chunk, and never cut a table. The size is only a limit for long sections. Then I measure recall for two or three limits on my golden set and keep the best.
</details>

<details><summary><b>pgvector or a dedicated vector database?</b></summary>

pgvector while everything fits comfortably in one Postgres, because permissions, transactions and joins come for free. I move the vectors out when the index no longer fits in memory or rebuilds take too long. For most companies that is tens of millions of chunks away.
</details>

<details><summary><b>How do you stop one company from seeing another's data?</b></summary>

In the database. Row-level security, with the company set for each transaction by the server and never by the user or the model. The cache is per company too, because a shared cache is a leak. A test asks for the other company's price through every strategy.
</details>

<details><summary><b>How do you reduce hallucination?</b></summary>

Four things, cheapest first. Better search, because most wrong answers begin with a missing page. An instruction and an honest way out: "say NOT_FOUND". Citations that code verifies. And a check that every number in the answer appears in a source. I say "reduce", because none of these removes it.
</details>

<details><summary><b>The answer needs five documents. Now what?</b></summary>

If it is a sum or a count, SQL over extracted fields. If it is a comparison, an agent that fetches each one with a precise tool. Raising top-k from 5 to 50 is the tempting answer, and it makes answers slower, more expensive and often worse.
</details>

<details><summary><b>How do you update or delete a document?</b></summary>

Replace all its rows in one transaction, so readers see the old version or the new one and never a mix. Delete removes the file, chunks, vectors and fields. Cached answers die by themselves, because the cache key contains the library's version.
</details>

<details><summary><b>How do you change the embedding model without downtime?</b></summary>

Vectors from two models cannot be compared, so I build a second index beside the first, fill it in the background, run the golden set against both, switch reads, and delete the old one a week later.
</details>

<details><summary><b>A worker dies in the middle. What happens?</b></summary>

The message was hidden, not deleted. It shows up again and another worker starts from the beginning. Saving replaces everything, so the second run cannot create duplicates. After three attempts it goes to the dead-letter queue and an alarm fires.
</details>

<details><summary><b>How do you know it works?</b></summary>

A golden set: questions with known answers and known pages, including some that have no answer. I measure search and answers separately. It runs before every merge, and a drop blocks the merge. In production I watch the share of "not found", failed citations and corrections by reviewers.
</details>

<details><summary><b>You use a model to judge answers. Can you trust it?</b></summary>

Only as far as I have checked it against people. In one well-known study a strong model agreed with humans 66% of the time once ties were counted ([paper](https://arxiv.org/abs/2306.05685)). So I use code wherever code can decide: page found, number present, citation valid.
</details>

<details><summary><b>Someone hides instructions in a PDF. What then?</b></summary>

Hidden text is removed when the PDF is read, and flagged. Visible instructions are still possible, so documents are marked as data in the prompt. That can fail, so the real protection is that the model has little power: its tools only read this company's data, and every action waits for a person.
</details>

<details><summary><b>Latency is critical. What do you change?</b></summary>

First I look at a trace. Usually re-ranking and generation take the time. Then: stream the answer so the first words come early, re-rank 10 candidates instead of 20, use a smaller model, cache repeated questions. I check the scoreboard after each step, because every one of these can cost quality.
</details>

<details><summary><b>What breaks first at 100 times the load?</b></summary>

The model provider's rate limit, long before our own code. Then the vector index. Then fairness: one customer's month end fills the queue for everybody, so each company needs its own share.
</details>

<details><summary><b>Why not fine-tune a model on the documents?</b></summary>

Fine-tuning teaches style and format, not facts you can look up. It cannot cite a page, cannot forget a deleted document and cannot respect permissions. I would fine-tune a small model for extraction once I have thousands of corrected examples.
</details>

<details><summary><b>Would you use a managed service instead?</b></summary>

For a first version, gladly: Bedrock Knowledge Bases or a similar service gets you naive to hybrid RAG in a day. I would build my own when I need extraction, links between documents, or control over isolation and evaluation, which is this system.
</details>

## Mistakes that cost the offer

- Drawing before asking what happens when the answer is wrong.
- Saying "vector database" before saying "requirements".
- An agent for a question that needs one search.
- Isolation as a `WHERE` clause, or worse, as a sentence in the prompt.
- No answer to "how do you know it works?"
- Numbers with no assumptions next to them.
