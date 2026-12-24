# 02 · Getting documents in, and understanding them

> **The question:** somebody uploads 500 files at nine in the morning. Some are photos, one has a chart, and one has a wrong total. What happens?
> **In the cloud after this step:** the files (S3) and the queue (SQS). The program and the database stay on your laptop.

## What we add

Storage, a queue, workers, Postgres, OCR, chart reading, extraction with rules, a review screen, and the first two pieces of AWS.

```mermaid
flowchart LR
    B([Browser]) -->|1 "I have a file"| A[Web app]
    A -->|2 a link for this file| B
    B -->|3 the file| S[(Storage)]
    S -->|4 arrived| Q[[Queue]] -->|5 take one| W[Worker]
    W --> R[Read] --> U[Understand] --> C{Rules hold?}
    C -->|yes| OK[ready]
    C -->|no| H[a person looks]
```

## Part one: getting them in

**First idea: do the work while the browser waits.** One file takes about 6 seconds: read, ask the model, save. 500 files are 50 minutes. The page times out, a restart loses everything, and nobody knows which files were done.

**Better: a ticket, like at the dry cleaner's.** Take the file, say "thank you" at once, and do the work in the back.

1. **The web app does not carry large files.** It hands out a link for one exact file, and the browser uploads straight to storage. (On the laptop, the web app also plays the role of S3.) The link knows the size and the fingerprint (SHA-256), so storage itself refuses anything else.
2. **Taking a job hides it. It does not delete it.** If the worker dies, the job shows up again and another worker takes it: after two minutes on the laptop, after six with SQS. That is `PostgresQueue.receive`, one SQL statement.
3. **So every job may run twice, and that must be harmless.** `Pipeline._save` deletes the old pieces of a document and inserts the new ones in one transaction. Twice gives the same result as once. The word for this is *idempotent*. (One exception: "Process again" also replaces what a person corrected.)
4. **Three attempts, then a person.** A damaged file fails at once, because trying again cannot repair it. A busy model is tried again after 5 and 10 seconds, on Lambda after six minutes. A file that kills the worker is stopped by counting: the attempt is counted when a job is taken, not when it fails. On AWS, SQS counts, and moves the job to the dead-letter queue. **What we would fix next:** in that last case the document still says "parsing", because nobody was left to write "failed".

**Every document has a state,** and every stage starts only from an allowed state: `uploading → queued → parsing → understanding → indexing → ready`, or `needs review`, or `failed` with the reason.

## Part two: reading them

A PDF is not text. It is a list of letters with positions, and sometimes it is only a picture.

| The page | Who reads it | Price |
|---|---|---|
| Has real text | The text inside the file. Headings and tables are rebuilt from positions | free, exact |
| Is a photo | OCR: from picture to letters. Tesseract on the laptop | free, small mistakes |
| Has text **and a chart** | A reader that can see: LlamaParse, or your language model | 3 credits, or about $0.0002 |

**The third row is the dangerous one,** because nothing looks wrong. Open `data/samples/extra/service-report-calder-q3-2026.pdf`. The text says "the chart shows the share of deliveries that arrived on time". The numbers are only in the picture. A normal pipeline stores the sentence, drops the picture, and tells nobody.

What we do in `ingestion/parse.py`:

1. Find pictures between 8% and 90% of the page. Smaller is a logo. Larger is a scan.
2. Cut out **only the picture** and send that to the reader. (The text of the page goes to your language model later, when it fills in the form.)
3. Put the answer back **where the picture stands**, inside its section, so it can be found and cited like any other text.
4. **If nobody could read it, say so.** The document goes to a person with "A picture on page 1 was not read". A slow reader must never lose the text of the page.

**We got point 3 wrong at first.** The chart was a section of its own, called "Figure on page 1". The question about the on-time rate then found the paragraph that *mentions* the chart, and not the chart: 0 right answers of 6. Now the table stands under the sentence that introduces it, and whoever finds the sentence finds the numbers: 20 of 20. One line of design, no new model.

**Who reads best?** We measured it, `scripts/compare_readers.py`:

| | A photo of an invoice | A chart |
|---|---|---|
| Tesseract (free) | 4 of 4 values, each on the right line, 0.5 s | 3 of 3 values, **none next to its month** |
| A model that can see (`gpt-6-luna`) | 4 of 4, 4.8 s, $0.0006 | 3 of 3, each next to its month, 1.7 s, $0.0002 |
| LlamaParse, cheap level (`cost_effective`) | 4 of 4, 4.2 s, 3 credits | 3 of 3, each next to its month, 2.6 s, 3 credits |
| LlamaParse, `agentic` | 4 of 4, 5.5 s, 10 credits | 3 of 3, each next to its month, 3.2 s, 10 credits |

Two lessons. **The expensive reader is not better everywhere.** For our plain photo, free OCR was enough. For a chart, OCR gives you a bag of numbers, and "94.2%" without "September" is not an answer. **And the cheap level of LlamaParse was as good as the expensive one here,** so start with the cheap one. (Two pictures are a small test. Repeat it with your own documents.)

**LlamaParse** is the document parser of LlamaIndex. Every account gets 10,000 free credits a month. The cheap level takes 3 credits a page, so that is about 3,300 pages. Set it up:

```bash
echo 'FIGURES=llamaparse' >> .env      # and LLAMA_CLOUD_API_KEY=... from https://cloud.llamaindex.ai
```

No key? `FIGURES=model` uses the model you already have. It must be a real one that can see: with `MODEL=offline` the chart is reported as not read. When the credits are used up, LlamaParse answers with error 402. A scan then goes to Tesseract, and a chart is reported to a person. We do not retry, because no retry brings the credits back.

**What this does not do:** charts drawn with lines instead of a picture are not found, and photos uploaded as JPG are not accepted, only PDFs.

## Part three: understanding them

1. **Classify.** A small, cheap model picks one of six types from the first 3,000 characters.
2. **Extract.** The model fills in a form (a Pydantic schema) for that type. It copies. It never calculates and never corrects.
3. **Check, with code.** Do the lines add up to the total? Is the due date after the invoice date? Is each required value really printed on the page?
4. **Decide.** Everything fine: `ready`. Something wrong: a person sees the page and the fields side by side.

Invoice BW-88342 is the proof. Its lines add up to $5,196.00, and it asks for $5,916.00. Two digits were swapped, and simple arithmetic caught it.

**Do not ask a model how sure it is.** It says 0.99 when it is wrong. Ask a question that has a right answer: is `5,916.00` printed on this page?

## Try it

```bash
docker compose up -d --wait && uv run docintel migrate && uv run docintel load && uv run docintel serve
```

Open http://localhost:8000. Drop in `data/samples/extra/service-report-calder-q3-2026.pdf` and look at **Review**. Then set `FIGURES`, restart, press **Process again**, and look at the document once more.

## Move it to the cloud: files and queue

Only two boxes move. The web app, the worker and the database stay on your laptop.

```mermaid
flowchart LR
    subgraph laptop [Your laptop]
        B([Browser]) --> A[Web app]
        W[Worker] --> P[(Postgres)]
    end
    subgraph aws [AWS]
        S[(S3)] -->|S3 tells the queue| Q[[SQS]]
    end
    B -->|the file| S
    Q -->|take a job| W
    W -->|read the file| S
```

```bash
aws login && terraform -chdir=infra init && terraform -chdir=infra apply -var region=<your region>
```

```bash
terraform -chdir=infra output -raw settings >> .env
```

Restart the app and upload a file. It is the same page, but now the browser sends the file to S3.

- **What changed in the business code?** One line: the worker marks a file as arrived, because S3 puts it on the queue without asking us.
- **Why these two, and why together?** S3 announces every new file on SQS, so one without the other does not work. And they are what you lose when a laptop dies. And they cost almost nothing: cents for thousands of files, and the first million queue requests a month are free.
- **We tested the path on a real account.** With the offline model, a file was `ready` 2.1 seconds after the upload. A real model adds its own few seconds. S3 refused a wrong file (400) and a page from another address (403).
- **Remove it:** `terraform -chdir=infra destroy -var region=<your region>`

## In the interview

<details><summary><b>Why not process the file inside the request?</b></summary>

"Because nobody needs the result in that second. I store the file, answer at once, and let workers do the slow part. A restart loses nothing, and when the queue grows I add workers. What I give up is an immediate result, so I have to show progress: every document has a state, and the page asks for it."
</details>

<details><summary><b>A worker dies half way. What happens?</b></summary>

"The message was hidden, not deleted, so it comes back and another worker starts from the beginning. That means a job can run twice. So saving is idempotent: it replaces all rows of the document in one transaction. After three attempts it stops. The document says failed and why. If the worker itself died, SQS moves the message to a dead-letter queue, and an alarm turns red."
</details>

<details><summary><b>The same file arrives twice. What then?</b></summary>

"I take the SHA-256 of the content before the upload. Company plus fingerprint is unique in the table, so the second upload gets the first document back and costs nothing. What I give up: a file with one changed letter is a new document. If versions matter, I link them, here by supplier and by the title of a policy."
</details>

<details><summary><b>How do you handle charts and photos? Do you send every page to a vision model?</b></summary>

"No. I start with the cheapest reader that works. Pages with text cost nothing. A photo of text goes to OCR. Only pictures inside a page go to a model that can see, cut out, so I pay for the picture and not for the page. I measured it: OCR was as good as the model on a scanned invoice, and useless on a chart, because it lost which number belongs to which month. If nobody can read a picture, a person is told. A silent gap is worse than an error."
</details>

<details><summary><b>LlamaParse, Textract or your own model?</b></summary>

"They sit behind the same interface, picture in and text out, so I can change my mind. I decide with my own documents: values found, values in the right place, price and time. Then come the questions that are not about quality. May this page leave our network? What happens when the service is down? For contracts under a strict agreement I would stay with OCR and a model inside our own cloud account."
</details>

<details><summary><b>How do you know that an extracted value is right?</b></summary>

"The schema guarantees the shape, not the truth. So I check with code: is each required value printed on the page, do the lines add up, are the dates in order. If a check fails, a person decides, and I store who it was. I never repair a value on my own, because then I would hide a wrong invoice instead of finding it."
</details>

<details><summary><b>How do you add a new document type?</b></summary>

"One class with its fields, one line in the registry, and the new name in the list of types and in the prompt that sorts documents. The pipeline does not change. The real work is somewhere else: ten examples with known answers, so that I can measure whether it works."
</details>

## What breaks next

Now everything is inside, and nobody can ask anything. And four contracts contain the same sentence, except for one number. That is [03 · Search](03-search.md).

**Read in this order:** `ports.py` → `ingestion/service.py` → `adapters/queue.py` → `ingestion/worker.py` → `ingestion/parse.py` → `adapters/vision.py` → `ingestion/understand.py` → `container.py`.
