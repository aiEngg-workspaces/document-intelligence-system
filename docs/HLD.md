# High-level design

What the boxes are, how data moves between them, and what happens when one of them fails.

## 1. The system on a laptop and on AWS

The same code runs in both places. Only the adapters change, and [`container.py`](../src/docintel/container.py) is the one file that chooses them.

```mermaid
flowchart LR
    B([Browser])
    subgraph AWS [AWS, ap-south-1. Nothing here runs when nobody uses it]
        URL[Function URL] --> API[Web Lambda<br/>FastAPI]
        S3[(S3)] -->|file arrived| SQS[[SQS]] --> W[Worker Lambda]
        SQS -.->|3 failed attempts| DLQ[[Dead-letter queue]] --> AL[Alarm]
        API --> DB[(Aurora PostgreSQL<br/>sleeps at zero)]
        W --> DB
        SSM[Parameter Store<br/>secrets] --> API & W
        API & W --> CW[CloudWatch logs]
    end
    LLM[Model provider<br/>Bedrock or OpenAI]
    B -->|ask| URL
    B -->|upload with a signed link| S3
    API --> LLM
    W --> LLM
```

| Part | Laptop | AWS | Why this one |
|---|---|---|---|
| Web app | uvicorn | Lambda with a Function URL | Streams answers, costs nothing while idle, no load balancer |
| Files | A folder | S3 | Large files never pass through our code |
| Queue | A Postgres table | SQS | Same three rules: hide, delete when done, show again if the worker dies |
| Worker | A thread | Lambda, started by SQS | One more file, one more worker, up to a limit we set |
| Data | Postgres 17 + pgvector | Aurora PostgreSQL, 0 to 2 ACU | One database for rows, words and vectors. It sleeps when idle |
| Models | Offline, or any provider | Bedrock or OpenAI | Behind one gateway |
| Photos of text | Tesseract | Tesseract, or Textract | Textract is not included in the AWS free plan |
| Charts and pictures | The language model, or LlamaParse | the same | Only the picture is sent, never the page. LlamaParse: 10,000 free credits a month, 3 for a page in the cheap level |
| Watching | Our own table, and Langfuse | CloudWatch, and Langfuse | Without a key nothing is sent. Their free cloud, or your own server |

**What we left out on purpose, and what it saves each month:** NAT gateway ($33), load balancer ($16), an always-on database ($44 at the smallest size), interface endpoints ($7 each). None of them makes this system better at this size.

## 2. A document arrives

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant A as Web app
    participant S as Storage
    participant Q as Queue
    participant W as Worker
    participant D as Database
    B->>A: name, size, SHA-256 of the file
    A->>D: insert (company, SHA-256) or find the existing one
    A-->>B: a link for exactly this file, valid for 5 minutes
    B->>S: PUT the file. Storage checks size and fingerprint
    S->>Q: "file arrived"
    Q->>W: one message
    W->>W: parse, understand, chunk, embed
    W->>D: replace this document's rows, in one transaction
    W->>Q: done, delete the message
    B->>A: status? (every 1.5 seconds)
    A-->>B: ready
```

**If something fails**

| What fails | What happens |
|---|---|
| The browser closes during the upload | The document stays in "uploading". Uploading the same file again continues where it stopped |
| The worker dies half way | The message shows up again after its timeout. The next run replaces everything, so nothing is doubled |
| The model is busy | Wait 5, then 10 seconds. After three attempts the document is "failed", with the reason |
| The file is broken or locked | "Failed" at once. Trying again cannot fix a file |
| The same file is uploaded twice | One document. The database has a unique rule on company and fingerprint |

## 3. A question arrives

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant A as Web app
    participant C as Cache
    participant R as Router
    participant S as Search
    participant M as Model
    B->>A: question
    A->>A: signed in? too fast? budget left?
    A->>C: same question, same library version?
    A->>R: one fact, or several steps?
    R-->>A: lookup
    A->>S: by meaning + by words, fuse, re-rank, follow links
    S-->>A: 5 to 7 chunks
    A->>M: numbered sources + question
    M-->>B: words, as they are written
    A->>A: do the citations exist? are the numbers in the sources?
    A-->>B: citations, warnings, time, cost, trace
```

## 4. Where time and money go

Measured with `gpt-6-luna` on 24 December 2026:

| Step | Time | Cost |
|---|---|---|
| Read and index one document | about 6 seconds, mostly waiting for the model | $0.0002 |
| One lookup, start to finish | 1,531 ms | $0.00009 |
| One routed question | 1,868 ms | $0.00016 |
| Everything, idle, for a month | – | about $0.20: 1 GB of images and 1 GB of data |

## 5. Protection, from the outside in

```mermaid
flowchart LR
    U([Request]) --> A[Access code<br/>signed session] --> L[Rate limit<br/>per user] --> B[Daily budget<br/>hard stop] --> R[Row-level security<br/>in the database] --> T[Tools tied<br/>to the user] --> Q[SQL allow-list<br/>read-only role] --> P[A person approves<br/>every action]
```

Each layer stops something the others cannot. The budget exists because AWS cost alerts arrive hours late, and a loop can spend a lot in an hour.
