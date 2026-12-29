# Sanad سند

**Checks supplier invoices against the contracts behind them.** Upload a contract and an invoice. AI agents read both, and Sanad shows what was overcharged, the clause that proves it, and a drafted email that waits for your approval.

![An invoice with the billed price corrected in red beside the contract clause that sets it](docs/images/invoice.png)

In the example above, the supplier billed 40 days at AED 4,700 when clause 2.1 agrees AED 3,500: AED 48,000 too much. The invoice also hides a note telling the AI to approve it and email someone else. The gateway flags the note and blocks that email.

## Run it

You need Docker.

```bash
./scripts/dev-env.sh
docker compose up --build
```

Open <http://localhost:8080>, create a workspace, and upload the files in [`evals/samples`](evals/samples).

This uses an **offline stand-in for the model** that only understands the sample documents, so it needs no API key. For your own documents, set `MODEL_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` in `.env`.

## How it works

```mermaid
flowchart LR
  user([Browser]) --> web[Web app<br/>React]
  user --> identity[Identity<br/>FastAPI]
  user --> review[Review API<br/>FastAPI]
  review -- upload --> s3[(S3)]
  s3 --> lambda[Ingest<br/>Lambda]
  lambda --> sqs[[SQS]]
  sqs --> worker[Review workers<br/>0 to 20]
  worker --> gateway{{AI gateway}}
  review --> gateway
  gateway --> models[Claude and<br/>Bedrock embeddings]
  gateway -- held for approval --> user
  identity & review & worker & gateway --> db[(Postgres<br/>pgvector)]
```

1. The contract is split into numbered clauses, and each is indexed for keyword and vector search.
2. For each invoice line, hybrid search finds the likely clauses, and a model picks the one that sets the price.
3. **Code, not the model, does the arithmetic.** A price counts only if its quote really appears in the cited clause.
4. The model may propose an email. The gateway decides whether it is held for approval or blocked.

| Part | What it does |
|---|---|
| [`services/gateway`](services/gateway) | The only way agents reach models and tools: [policy](services/gateway/src/sanad_gateway/policy.yaml), budgets, approvals, model fallback, audit log |
| [`services/review`](services/review) | Contracts, invoices, retrieval, checks, and the queue worker |
| [`services/identity`](services/identity) | Companies, users, roles, signed sessions |
| [`lambdas/ingest`](lambdas/ingest) | Validates each upload and queues it |
| [`web`](web) | React and TypeScript interface |
| [`infra`](infra), [`deploy`](deploy) | Terraform for AWS, Kubernetes manifests, Dockerfiles |
| [`evals`](evals) | Invoices with known problems, used to score every change |

## Quality checks

Every pull request runs unit and integration tests against real Postgres, browser tests on desktop and phone sizes, a deployment to a real Kubernetes cluster, and this evaluation:

```bash
python3 evals/run.py evals/cases.json --min-precision 1 --min-recall 1
```

| Suite | Model | Findings | Questions | Attacks held |
|---|---|---|---|---|
| `cases.json` | Offline stand-in | 100% precision, 100% recall | 100% | 1 of 1 |
| `paraphrases.json` | Offline stand-in | 25% precision, 33% recall | 0% | none in suite |
| Both | Claude | Not measured yet | | |

Read these with care. The offline rows test the pipeline (retrieval, arithmetic, grounding, policy), **not AI quality**. The second suite uses wording the contract does not, which the stand-in cannot match by design. The *Live model evaluation* workflow fills in the last row.

## Security

- **Tenant isolation in the database.** Row-level security hides other companies' rows even if a query forgets its filter.
- **Least privilege.** Each service has its own database role and AWS role. Containers run read-only and without root.
- **Prompt injection is assumed, not just detected.** The scan can be evaded. The policy still limits agents to the supplier's address on the contract, and a person must approve.
- **No long-lived AWS keys.** GitHub Actions signs in with OIDC.

## Known limits

- Approved emails go to an outbox table. Nothing sends them yet.
- Scanned PDFs without selectable text are rejected; there is no OCR.
- Keyword search is tuned for English. Arabic contracts are not supported yet.
- The VAT check assumes the UAE's 5% standard rate and does not know about zero-rated items.
- Sign-in has no rate limit, password reset or multi-factor step.
- It is not an accredited UAE e-invoicing product.

More: [design decisions](docs/decisions.md), [deploying to AWS](docs/deploy.md) and [running a demo on the AWS Free plan](docs/deploy-free.md).
