# 07 · Shipping it

**The question:** nobody uses it on Sunday. What does Sunday cost?

**Added:** adapters for S3, SQS, Bedrock and Textract, IAM sign-in to Aurora, a Dockerfile with two targets, Terraform, and scripts to deploy and remove everything.

```mermaid
flowchart LR
    B([Browser]) -->|ask| U[Function URL] --> L[Web Lambda] --> A[(Aurora<br/>sleeps at zero)]
    B -->|upload| S[(S3)] --> Q[[SQS]] --> W[Worker Lambda] --> A
    Q -.-> D[[Dead letters]] --> AL[Alarm]
```

**What changed in the business code?** Two comments and no logic. One file is new: a re-ranker that asks the language model, because the small re-ranker model would make the image much bigger. See for yourself: `git diff origin/06-trust origin/07-aws --stat -- src/docintel/ingestion src/docintel/retrieval src/docintel/agents`

**Try it:** follow [AWS.md](../AWS.md). About ten minutes, and cents of credit.

**Three ideas to take away**

1. **Know what costs money while idle.** The usual suspects are a NAT gateway ($33), a load balancer ($16) and an always-on database ($44): $93 a month before the first user.
2. **No passwords.** The functions sign in to the database with tokens that live for 15 minutes.
3. **A public address needs its own guards:** access code, rate limit, budget.

**Read in this order:** `adapters/aws.py` → `lambda_worker.py` → `Dockerfile` → `infra/main.tf`.

**In an interview:** "What breaks first at ten times the load?" "Lambda or containers?" "Where are the secrets?"
