# 05 · Close the laptop

> **The question:** nobody uses it on Sunday. What does Sunday cost?
> **In the cloud after this step:** everything.

## What we add

The program itself moves: two Lambda functions from one Dockerfile, permissions, secrets, a public address, and one script for each direction, in and out.

```mermaid
flowchart LR
    B([Browser]) -->|ask| U[Public address] --> L[Web Lambda] --> A[(Aurora<br/>sleeps at zero)]
    B -->|upload| S[(S3)] --> Q[[SQS]] --> W[Worker Lambda] --> A
    Q -.->|3 failed attempts| D[[Dead letters]] --> AL[Alarm]
    L & W -.-> F[Langfuse]
```

## The road so far

You did not "migrate to the cloud". You moved one box at a time, and the system worked after every step.

| Step | What moved | Why at that moment | What you could do after it |
|---|---|---|---|
| 1 | nothing | One file is easier to understand than ten services | Explain RAG |
| 2 | files → S3, queue → SQS | You cannot lose other people's files | Lose the laptop and keep the documents |
| 3 | database → Aurora | A second person needs the same data | Work from two laptops |
| 4 | traces → Langfuse | You cannot improve what you do not see | Prove that a change is better |
| 5 | the program → Lambda | Users should not depend on your laptop | Close it |

**This works because of one decision in step 2:** the business code asks for a *shape* ("put a file", "take a job"), and `container.py` chooses what is behind it. See for yourself how little logic changed:

```bash
git diff origin/04-agents origin/05-cloud --stat -- src/docintel/ingestion src/docintel/retrieval src/docintel/agents
```

## How it works

1. **Know what costs money while nobody comes.** The usual suspects are a NAT gateway ($33 a month), a load balancer ($16) and an always-on database ($44): $93 before the first user. We use none of them. Sleeping, this system costs about 20 cents a month.
2. **Functions instead of servers.** Lambda runs when a question or a file arrives and costs nothing in between. The price: the first word after a pause comes later.
3. **One recipe, two images.** The web app and the worker are the same code with another start command. So there is one thing to test.
4. **No passwords.** The functions sign in to the database with a token that lives 15 minutes. Keys for the models sit in Parameter Store, encrypted.
5. **Few permissions.** The web app can put a job on the queue but not read it. The worker can read and delete. Files, models and secrets are still shared by both, and we would split them next.
6. **A public address needs its own guards:** access code, rate limit, budget. A budget alert from AWS arrives hours late, so our own budget stops within one call. It counts the language model, and not LlamaParse.
7. **Lambda freezes the program after each request.** Whatever waits in the background is frozen too. So traces are sent before the function ends. Forget that, and the last trace is often missing.

## Try it

Follow [AWS.md](../AWS.md). About ten minutes, and cents of credit.

```bash
REGION=<your region> infra/deploy.sh
```

Outside Asia-Pacific, first set the small model of your part of the world, for example `export TF_VAR_small_model=bedrock_converse:us.amazon.nova-lite-v1:0`.

**Did you come from step 3?** Use the same model for the vectors as there. With OpenAI that is `export TF_VAR_embedder=openai TF_VAR_openai_api_key=<your key>` before you deploy. The default here is Bedrock, and vectors from two models cannot be compared.

And back to zero:

```bash
REGION=<your region> infra/destroy.sh
```

**The Terraform files follow the steps:** `files_and_queue.tf` (step 2), `database.sh` (step 3), `functions.tf` and `permissions.tf` (step 5).

## In the interview

<details><summary><b>How would you move an existing system to the cloud?</b></summary>

"One box at a time, and the system must work after every step. First files and the queue, because losing them hurts most and they cost almost nothing. Then the database, when a second person needs the data. Then monitoring, before the program, because I want to see what happens when I move it. The program comes last. It only works if the code asks for a shape and not for a product, so I build that first."
</details>

<details><summary><b>Lambda or containers?</b></summary>

"Lambda while traffic comes in waves and the work takes under a few minutes. Nobody comes on Sunday, so Sunday costs nothing. I give up fast first answers after a pause, and I must keep the image small. I change my mind when there is steady traffic all day, when one job takes longer than 15 minutes (the hard limit of Lambda, ours is two), or when I need a GPU. The images are normal containers, so that move is not a rewrite."
</details>

<details><summary><b>What does it cost, and where does the money go?</b></summary>

"Asleep, about 20 cents a month, all of it storage. Awake, the database is the largest part and the models are small: about $0.0001 for a simple question and $0.0004 for one with the agent. I would say these numbers together with their assumption: a very cheap model and short contexts. With a large model, the model becomes the bill."
</details>

<details><summary><b>What breaks first at 100 times the load?</b></summary>

"I expect the rate limit of the model provider first, before our own code. Then the vector index. Then fairness: the month end of one customer fills the queue for everybody, so each company needs its own share. I would test exactly that, and not only the average load."
</details>

<details><summary><b>Where are the secrets?</b></summary>

"The best secret is one that does not exist: the database uses tokens from the role of the function. The keys for the model and for monitoring are in Parameter Store, encrypted, and read when a function starts. They are not in the image, in the code or in a log. One place people forget: Terraform writes them into its state file, so that file must be protected. What I would add for a bigger company: automatic rotation."
</details>

<details><summary><b>How do you deploy without breaking it?</b></summary>

"The tests and the quality gate run on GitHub first, and they are free. Our small script does not wait for them, a real pipeline must. To go back, I check out the old commit and deploy again. Database changes are numbered files that only add. And I look at the traces for the first minutes, because a deployment is finished when I have seen it work."
</details>

## What we would do next for a real company

A real sign-in, its own share of the queue for each customer, backups that somebody has tested, and a second region only if somebody pays for it. The list is in [AWS.md](../AWS.md#moving-from-this-to-a-big-company).

**Read in this order:** `infra/main.tf` → `files_and_queue.tf` → `functions.tf` → `permissions.tf` → `Dockerfile` → `lambda_worker.py`.
