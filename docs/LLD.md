# Low-level design

The classes, why they are shaped this way, and the pattern behind each one. If you can explain this page, you can answer "do the LLD of a document processing pipeline".

## 1. The map

```mermaid
classDiagram
    direction LR
    class DocumentService { start_upload() uploaded() list() get() delete() }
    class Worker { handle(job) run_once() }
    class Pipeline { run(tenant, document) }
    class Assistant { ask(user, question, strategy) }
    class Retriever { naive() hybrid() rerank() advanced() corrective() }
    class Gateway { text() stream() structured() chat() }
    class ObjectStore { <<port>> upload_link() put() get() delete() }
    class JobQueue { <<port>> send() receive() done() retry() }
    class Embedder { <<port>> documents() query() }
    class Reranker { <<port>> rank() }
    class LLM { <<port>> text() stream() structured() chat() }
    class Database { <<port>> tenant() system() }
    DocumentService --> ObjectStore
    DocumentService --> JobQueue
    Worker --> JobQueue
    Worker --> Pipeline
    Pipeline --> Gateway
    Pipeline --> Embedder
    Assistant --> Retriever
    Assistant --> Gateway
    Retriever --> Embedder
    Retriever --> Reranker
    Gateway --> LLM
    LocalStore ..|> ObjectStore
    S3Store ..|> ObjectStore
    PostgresQueue ..|> JobQueue
    SqsQueue ..|> JobQueue
    LangChainLLM ..|> LLM
    OfflineLLM ..|> LLM
```

## 2. The patterns, and the problem each one solves

| Pattern | Where | The problem |
|---|---|---|
| **Ports and adapters** | `ports.py`, `adapters/` | Run on a laptop and on AWS without an `if` in the business code |
| **Strategy** | `retrieval/strategies.py` | Eight ways to search behind one signature, so they can be swapped and measured |
| **Pipeline** | `ingestion/pipeline.py` | Five stages, each testable alone |
| **State machine** | `domain.NEXT` | Each stage starts only from an allowed state, so a late message cannot restart a document that has failed. For a finished document it only repeats the work, which is safe |
| **Registry** | `ingestion/schemas.SCHEMAS` | A new document type is one class and one line |
| **Gateway** | `models/gateway.py` | Retries, fallback, budget and cost live in one place, not in twenty |
| **Composition root** | `container.py` | One file knows every concrete class |

**What we did not use:** no base classes, no factories of factories, no framework for dependency injection. Constructors take what they need. In an interview, say what you left out. It shows judgement.

## 3. The document's life

```mermaid
stateDiagram-v2
    [*] --> uploading: link given
    uploading --> queued: file arrived
    queued --> parsing
    parsing --> understanding
    understanding --> indexing
    indexing --> ready
    indexing --> needs_review: a rule failed
    needs_review --> ready: a person approved
    parsing --> failed
    understanding --> failed
    indexing --> failed
    failed --> queued: try again
    ready --> queued: process again
```

The move is one SQL statement: `update … set status = 'parsing' where id = … and status in (allowed)`. If it changes no row, somebody else was faster. That is optimistic locking without a version column.

## 4. The data

```mermaid
erDiagram
    documents ||--o{ chunks : "cut into"
    documents ||--o| extractions : "understood as"
    documents ||--o{ links : "changes or replaces"
    documents { uuid id PK
        text tenant_id "row-level security"
        text sha256 "unique per tenant"
        text status
        text doc_type
        text supplier
        bool current "false once replaced" }
    chunks { bigint id PK
        text context "what this chunk is about"
        text text
        int page "for the citation"
        vector embedding "HNSW index"
        tsvector words "GIN index" }
    extractions { uuid document_id PK
        jsonb data "shape of a Pydantic schema"
        jsonb confidence
        jsonb issues }
    links { uuid from_id FK
        uuid to_id FK
        text kind "amends, replaces, billed_under" }
```

**Why JSON for the fields?** Every document type has different ones. The Pydantic schema guards the shape on the way in, and four SQL views (`invoices`, `invoice_lines`, `contracts`, `contract_prices`) give it back as normal columns.

## 5. Four pieces of code worth reading

### Idempotent save
[`Pipeline._save`](../src/docintel/ingestion/pipeline.py): delete this document's chunks, insert the new ones, update the status, all in one transaction. Running it twice gives the same result as running it once. That property is what makes "just retry" a safe answer to almost every failure.

### A queue in one SQL statement
[`PostgresQueue.receive`](../src/docintel/adapters/queue.py): `for update skip locked` lets many workers take jobs without waiting for each other. Attempts are counted when a job is *taken*, so a file that crashes the worker still runs out of attempts.

### Confidence from evidence
[`understand.confidence`](../src/docintel/ingestion/understand.py): 1.0 if the value is printed in the document, 0.9 if it was read from a picture, 0.3 if we cannot find it. A date the model wrote as `2026-07-01` also matches "1 July 2026".

### SQL from a model
[`agents/sql.check_sql`](../src/docintel/agents/sql.py): parse the query into a tree and allow only one `SELECT`, four tables and known functions. Then run it as a role that can only read, with a three-second limit. A list of forbidden words would miss `set_config`. A list of allowed things does not.

## 6. The agent

```mermaid
flowchart LR
    S((start)) --> R{route}
    R -->|lookup| L[search and answer] --> E((end))
    R -->|analysis| T[think] -->|wants a tool| A[act] --> T
    T -->|done, or 8 steps used| C[check numbers] --> E
```

Tools belong to one user when they are created, so the model has no parameter for "which company". Errors come back as text, so the model can read them and try something else. After eight steps the tools are taken away and it has to answer.

## 7. How it is tested

| Level | What | How many |
|---|---|---|
| Rules and parsing | Real PDFs, no database | 25 |
| Pipeline and search | Real Postgres: retries, repeats, isolation, dangerous SQL, private data | 85 |
| Through the web app | Upload, ask, review, approve, wrong company | 9 |
| Charts and photos | Found, cut out, read, and reported when nobody could read them. The real LlamaParse client against a pretend server | 10 |
| AWS adapters | S3, SQS, secrets and the Lambda worker against a simulated AWS. Bedrock and Textract have no tests | 8 |
| Langfuse | What would be sent, and what must never be sent. Nothing leaves the test | 7 |
| Quality | 39 questions with known answers. Search, fields and isolation are checked on every push, for free. Answers are scored by hand-started runs, because they cost money | `docintel eval --gate` |

No test calls a paid model. An offline stand-in returns the same shapes, so the tests are free and always give the same result.
