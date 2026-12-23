# 06 · Can you prove it, and is it safe?

**The question:** your manager asks "is the new version better?" What do you show?

**Added:** a golden set and a scoreboard, traces, a cache, rate limits, a daily budget, redaction.

```mermaid
flowchart LR
    G[39 questions with known answers] --> S[Every strategy] --> M1[Did search find the page?] & M2[Is the answer right?] --> B[Scoreboard] --> D{Worse than before?}
    D -->|yes| X[Do not ship]
    D -->|no| Y[Ship]
```

**Set it up:** `uv run docintel migrate`

**Try it**

```bash
uv run docintel eval --strategies naive,advanced,auto
```

Then open **Quality** and look at the lower table: every strategy fails at something different. In **Operations**, open a trace and find the slowest step.

**Three ideas to take away**

1. **Two numbers, not one.** If search did not find the page, no prompt will help.
2. **Use code to judge wherever code can judge.** A model as a judge must itself be checked against people.
3. **Every limit exists because of a bill or a leak.** The budget stops spending within one call; AWS cost alerts take hours.

**Read in this order:** `evals/metrics.py` → `evals/run.py` → `platform/tracing.py` → `platform/guard.py` → `platform/cache.py`.

**In an interview:** "How do you know it works?" "How do you stop it getting worse?" "How do you cache answers without leaking them?"
