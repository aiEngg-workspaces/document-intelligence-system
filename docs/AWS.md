# Running it on AWS

Built for a new account with free credits. When nobody uses it, it costs about 20 cents a month for storage. Every command here was run against a real account on 24 December 2026.

**This page is the last step.** You can also move one piece at a time, and the program stays on your laptop until the end: [files and queue](steps/02-documents.md#move-it-to-the-cloud-files-and-queue), then [the database](steps/03-search.md#move-it-to-the-cloud-the-database), then [the traces](steps/04-agents.md#move-it-to-the-cloud-the-eyes). Everything below also works from zero.

## Before you start

| You need | Check with |
|---|---|
| AWS CLI 2.32 or newer | `aws --version` |
| Terraform 1.9 or newer | `terraform -version` |
| Docker, running | `docker info` |
| uv | `uv --version` |

**Your region.** New AWS accounts are tied to one region, shown at the top right of the console. Every command below uses `REGION`; ours was `ap-south-1`. Another region is refused with "explicit deny in a service control policy".

**Your models.** Bedrock answers "your account is currently being verified" for the first hours of a new account. Until then, use an OpenAI key.

## Deploy

```bash
aws login
```

```bash
REGION=ap-south-1 infra/deploy.sh
```

With OpenAI instead of Bedrock, set these first:

```bash
export TF_VAR_openai_api_key=<your key> TF_VAR_model=openai:gpt-6-luna TF_VAR_small_model=openai:gpt-6-luna TF_VAR_embedder=openai
```

**Traces to Langfuse** (optional). A function on AWS cannot see your laptop, so use their free cloud or your own public server:

```bash
export TF_VAR_langfuse_public_key=<pk-lf-...> TF_VAR_langfuse_secret_key=<sk-lf-...>
```

The script prints the address and the access code. It is safe to run again. It takes about ten minutes the first time, mostly uploading the images.

| Step | What it creates |
|---|---|
| 1 | The database. A small script, because Terraform cannot create this kind of Aurora cluster yet |
| 2–3 | A place for images, and the two images: web app and worker |
| 4 | Tables, indexes and isolation rules |
| 5 | Storage, queue, functions, permissions, secrets, alarm and budget |

## What it costs

| Part | While you use it | While you sleep |
|---|---|---|
| Lambda | 1 million requests a month are free | $0 |
| Aurora | $0.12 per capacity unit per hour, between 0.5 and 2 units | $0 after five quiet minutes |
| Aurora storage | $0.10 per GB a month | the same |
| S3, SQS, Parameter Store | fractions of a cent | fractions of a cent |
| Images | $0.10 per GB a month | the same |
| Models | about $0.0001 for a simple question and $0.0004 with the agent, with a very cheap model | $0 |

**Four stops, so that it cannot surprise you:**
1. The app refuses to call a model once `daily_ai_budget_usd` is spent.
2. At most three workers run at once.
3. The database never grows past 2 units.
4. AWS sends an email at 50% and 100% of `monthly_budget_usd`, if you set `alert_email`. It arrives hours late, so it is the last line and not the first.

On the AWS free plan, the account cannot be charged at all. When the credits are gone, it stops.

## Remove everything

```bash
REGION=ap-south-1 infra/destroy.sh
```

## When something is wrong

| You see | It means | Do |
|---|---|---|
| The first answer takes 20 seconds | The database was asleep | Nothing. Ask one question before a demo |
| A document stays in "uploading" | The file never reached S3 | Upload it again. Check the browser console for a CORS error |
| A document is "failed" | The reason is shown under its name | Fix the file, or press "Process again" |
| The dead-letter alarm | A document failed every attempt | Read the worker log below |
| "The daily AI budget is used up" | The stop worked | Raise `daily_ai_budget_usd`, or wait until tomorrow |
| 403 from the address | One of the two permissions is missing | AWS needs both `lambda:InvokeFunctionUrl` and `lambda:InvokeFunction` since October 2025. Run the deploy again |

```bash
aws logs tail /aws/lambda/docintel-worker --since 10m --region ap-south-1
```

**Rolling back.** The script builds what is in your folder, so go back first and then deploy:

```bash
git checkout <older commit> && REGION=ap-south-1 infra/deploy.sh
```

## Moving from this to a big company

Swap parts, not the design:

| Today | At a larger company | Why |
|---|---|---|
| Access code | Cognito or company single sign-on | Real people, real roles |
| Function URL | CloudFront, a web firewall, a custom domain | Protection against floods |
| Lambda | ECS or EKS, from the same Dockerfile | Steady traffic is cheaper on containers |
| Aurora reached over the internet with IAM tokens | Aurora inside a private network | Company policy usually demands it |
| One region | One full stack per region | Data must stay in its country |
