# 03 · Understanding documents

**The question:** the PDF is text to us. What is it to a machine, and how sure can we be?

**Added:** OCR, layout, classification, extraction, rules, a review screen, and the model gateway.

```mermaid
flowchart LR
    P[Page] -->|has text| T[Text layer]
    P -->|is a picture| O[OCR]
    T & O --> C[What is it?] --> E[Fill in the form] --> R{Do the rules hold?}
    R -->|yes| OK[ready]
    R -->|no| H[a person looks]
```

**Try it**

```bash
uv run docintel migrate && uv run docintel load --again && uv run docintel serve
```

Open **Review**. Invoice BW-88342 is waiting: its lines add up to $5,196.00, but it asks for $5,916.00. Two digits were swapped, and simple arithmetic caught it.

**Three ideas to take away**

1. **The model reads, code checks.** A schema guarantees the shape of the answer, not that it is true.
2. **Do not ask a model how sure it is.** Check whether the value is printed on the page.
3. **A person is part of the design,** not a sign that it failed. The goal is to send them the right five percent.

**Read in this order:** `ingestion/parse.py` → `ingestion/schemas.py` → `ingestion/understand.py` → `models/gateway.py`.

**In an interview:** "How do you detect a bad extraction?" "What if the classifier is wrong?" "How do you add a new document type?" (One class and one line.)
