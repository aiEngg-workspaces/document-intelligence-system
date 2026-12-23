# 05 · When one search is not enough

**The question:** "How many invoices came in November?" No page contains that sentence.

**Added:** a router, an agent with six tools, text-to-SQL, and approval by a person.

```mermaid
flowchart LR
    Q([Question]) --> R{Router}
    R -->|written on a page| L[Search and answer]
    R -->|several steps| T[Think] -->|use a tool| A[Act] --> T
    T --> C[Check the numbers]
    A -.->|wants to act| P[Waits for a person]
```

**Set it up:** `uv run docintel migrate && uv run docintel serve`

**Try it:** with a real model in `.env`:

- How many invoices are dated in November 2026?
- Is invoice INV-2098 billed at the correct price per mile?
- Dispute invoice INV-2098 if it is overcharged. Then open **Review** and decide.
- With the big library loaded, as "Halvern Robotics, full library": Which invoices charge more than the contract price?

**Three ideas to take away**

1. **Most questions do not need an agent.** The router keeps the short path short.
2. **A loop needs a limit in code.** After eight steps the tools are taken away.
3. **The model proposes, a person decides.** There is no tool that performs an action.

**The trap to show:** `tests/test_questions.py::test_dangerous_sql_never_reaches_the_database`. One of those queries is a plain `SELECT` that would switch off the wall between two companies.

**Three bugs we made, because yours will look the same**

- **A price is only right for a time.** Our first SQL view knew the signed prices but not the amendments, so it accused an invoice that was correct. Now every price has a `valid_from` and a `valid_until`, and the invoice date picks the right one.
- **An empty result looks like an answer.** The user wrote "SM-40 servo motor", the invoice says "Servo motor SM-40", the query found nothing, and the agent said "not in your documents". Now the tool explains that nothing matched and what to try. The agent reads that and gets it right on the second attempt. Write tool results for the model, as you write error messages for people.
- **Asking twice started two disputes.** The upload was safe to repeat and the action was not. Now the database allows one waiting proposal for each invoice, and a second question only updates the reason.

**Read in this order:** `agents/graph.py` → `agents/tools.py` → `agents/sql.py`.

**In an interview:** "Workflow or agent?" "How do you stop a loop?" "Would you let a model write SQL?"
