# 07 · Shipping it

**The question:** nobody uses it on Sunday. What does Sunday cost?

**Added:** adapters for S3, SQS, Bedrock and Textract, IAM sign-in to Aurora, a Dockerfile with two targets, Terraform, and scripts to deploy and remove everything.

```mermaid
flowchart LR
    B([Browser]) -->|ask| U[Function URL] --> L[Web Lambda] --> A[(Aurora<br/>sleeps at zero)]
    B -->|upload| S[(S3)] --> Q[[SQS]] --> W[Worker Lambda] --> A
    Q -.-> D[[Dead letters]] --> AL[Alarm]
```

**What changed in the business code?** Nothing. Run `git diff 06-trust 07-aws -- src/docintel/ingestion src/docintel/retrieval` and see.

**Try it:** follow [AWS.md](../AWS.md). About ten minutes, and cents of credit.

**Three ideas to take away**

1. **Know what costs money while idle.** The four usual suspects are a NAT gateway, a load balancer, an always-on database and private endpoints: about $90 a month before the first user.
2. **No passwords.** The functions sign in to the database with tokens that live for 15 minutes.
3. **A public address needs its own guards:** access code, rate limit, budget.

**Read in this order:** `adapters/aws.py` → `lambda_worker.py` → `Dockerfile` → `infra/main.tf`.

**In an interview:** "What breaks first at ten times the load?" "Lambda or containers?" "Where are the secrets?"
