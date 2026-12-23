# 02 · Getting documents in

**The question:** somebody uploads 500 files at nine in the morning. What happens?

**Added:** storage, a queue, workers, Postgres, a web page with a library.

```mermaid
flowchart LR
    B([Browser]) -->|1 register| A[API]
    B -->|2 upload with a signed link| S[(Storage)]
    S --> Q[[Queue]] --> W[Worker] --> D[(Postgres)]
```

**Try it**

```bash
docker compose up -d --wait && uv run docintel migrate && uv run docintel serve
```

Open http://localhost:8000, drop in a few files from `data/samples/halvern`, and watch the status move. Then upload the same file again.

**Three ideas to take away**

1. **The API never touches a large file.** It hands out a link for one exact file and goes back to work.
2. **Receiving a job hides it, it does not delete it.** If the worker dies, the job comes back.
3. **So every job may run twice, and that must be harmless.** `Pipeline._save` replaces a document's rows in one transaction.

**Read in this order:** `ports.py` → `ingestion/service.py` → `adapters/queue.py` → `ingestion/worker.py` → `container.py`.

**In an interview:** "Why not process the file inside the request?" "What if the worker dies half way?" "What if the same file arrives twice?"

**Isolation is already here.** Look at `protect()` in `migrations/001_documents.sql`. It is the first requirement, so it exists from the first table.
