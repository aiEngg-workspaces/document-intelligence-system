# Decisions

Nine choices that shaped the system. Each one says what we picked, what we gave up, and when we would change our mind. That last line is what interviewers listen for.

## 1. Uploads go straight to storage, and a queue does the rest

**Picked:** the browser uploads to S3 with a signed link. The arrival starts a worker through a queue.
**Instead of:** sending the file through the API and processing it in the request.
**Because:** a 20 MB file holds a web process for as long as the user's connection is slow, and processing takes longer than any request should. With a queue, a burst makes people wait. It does not make the system fall over.
**We give up:** an immediate result. The page has to ask for the status.
**Change our mind when:** documents are tiny and must be ready within a second.

## 2. One Postgres for rows, words and vectors

**Picked:** Postgres with pgvector.
**Instead of:** a separate vector database next to a relational one.
**Because:** one transaction replaces a document's rows, chunks and vectors together, so search can never show half a document. Permissions work on vectors as well, with the same rule. One system to run, back up and pay for.

| | Postgres + pgvector | OpenSearch | S3 Vectors |
|---|---|---|---|
| Vectors, words and rows together | yes | words and vectors | vectors only |
| Row-level security | yes | per index or filter | filter |
| Cheapest idle cost | $0 compute when asleep (Aurora) | serverless, can scale to zero | storage only |
| Comfortable size | tens of millions of chunks | billions | billions, slower answers |

**We give up:** true BM25 keyword ranking, and very large scale.
**Change our mind when:** we pass a few tens of millions of chunks, or keyword quality becomes the weak spot in the scoreboard.

## 3. Isolation lives in the database

**Picked:** row-level security, with the company set for each transaction.
**Instead of:** `where tenant_id = …` in every query.
**Because:** one forgotten `WHERE` is a data leak, and new queries are written every week. Here a forgotten `WHERE` returns too little, never too much.
**We give up:** a little speed, and some convenience for admin tasks.
**Change our mind when:** a customer demands their own database. Then the same code runs with one database per company.

## 4. Confidence comes from evidence, not from the model

**Picked:** check that a value is printed on the page, and that the arithmetic works.
**Instead of:** asking the model "how sure are you?"
**Because:** models say 0.99 when they are wrong. "Is `5,916.00` on this page?" has a right answer.
**We give up:** confidence for values that are not printed literally, such as "ninety days".
**Change our mind when:** we have enough corrected documents to calibrate a proper score.

## 5. Two paths: a short one and an agent

**Picked:** a router sends each question to one search, or to an agent with tools.
**Instead of:** an agent for everything.
**Because:** most questions need one search. An agent takes longer, costs more and is harder to test.
**We give up:** simplicity. The router can be wrong, so it is part of the golden set.
**Change our mind when:** agents become as fast and as predictable as a search.

## 6. The agent proposes, a person decides

**Picked:** an action becomes a row in the `approvals` table, and only a reviewer can change it.
**Instead of:** pausing the agent's process until somebody clicks, which is what LangGraph's `interrupt()` does.
**Because:** a row survives restarts, deployments and weekends. It needs no process waiting, which suits Lambda.
**We give up:** the agent cannot continue its own thought after the approval.
**Change our mind when:** the work after the approval is long. Then use `interrupt()` with a Postgres checkpointer, or a workflow engine.

## 7. Serverless, with nothing that costs money while idle

**Picked:** Lambda, SQS, S3 and an Aurora database that sleeps.
**Instead of:** containers behind a load balancer inside a private network.
**Because:** the load is bursty and small. The parts we skipped (NAT gateway, load balancer, always-on database) cost about $93 a month before the first user arrives.
**We give up:** the first question after a quiet time is slow, because the database needs about 20 seconds to wake up.
**Change our mind when:** there is steady traffic all day. Then containers on ECS are cheaper, and the Dockerfile already builds them.

## 8. A picture becomes text when the document arrives

**Picked:** find pictures inside a page, have only the picture read by a model that can see or by LlamaParse, and store the answer in the place where the picture stands.
**Instead of:** embeddings of page images, or showing pictures to the model at question time.
**Because:** after that, everything else works without a change: search, sources, the check that every number stands in a source. It costs once for each picture, not once for each question. And if nobody can read a picture, a person is told.
**We give up:** what a picture shows and no reader wrote down, such as colours or a trend that nobody described. And charts drawn with lines are not found.
**Change our mind when:** many documents are mostly pictures, such as drawings or slides. Then page-image embeddings such as ColPali are worth their storage.

## 9. Our own trace format, with Langfuse following along

**Picked:** `tracing.py` is the only thing the code knows. Langfuse receives a copy when there is a key.
**Instead of:** Langfuse calls all over the business code, or only our own table.
**Because:** tests need no server, learners need no account, and the tool can be replaced in one file. Langfuse adds what a table cannot: scores next to traces, filters, comparisons. It is open source, so sensitive traces can stay in our own network.
**We give up:** some of its automatic extras, such as seeing the exact prompt. We leave it out on purpose, because the prompt contains pages of contracts.
**Change our mind when:** the whole company already uses another tool that speaks OpenTelemetry.
