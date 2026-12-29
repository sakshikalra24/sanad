# Design decisions

### Microservices, at this size?
One service would be simpler, and for a small team it would be the right start. Three boundaries earn their cost here. The **gateway** must be impossible to bypass, so agents hold no model keys. **Identity** is the only holder of the signing key. **Workers** scale with the queue while the API scales with people, so they deploy separately but share one image and one codebase.

### One database, separate schemas
Each service has its own schema, migrations and login, and cannot read another's tables. That keeps the option to split later without paying for three databases now. The cost is a shared point of failure.

### The model reads, code decides
Models misread sums and sound sure about it. So the model returns quotes and figures, `checks.py` does the arithmetic with decimals, and `ground()` drops any price whose quote is not in the cited clause. A dropped price appears as "not covered by the contract", so a mistake sends a person to look rather than passing quietly.

### Hybrid search without a vector index
Keywords catch exact terms and vectors catch paraphrases. Reciprocal rank fusion merges the two without tuning scores. Every search is limited to one contract, so Postgres compares a few dozen clauses exactly. An approximate index would lose recall and gain nothing. Searching across all contracts would change that.

### Policy before detection
Prompt-injection scanners can be evaded, so the scan only warns. The real protection is that an agent's possible actions are few: one kind of email, to one address taken from the contract record, after a person approves. The test model is deliberately gullible to prove this holds.

### Messages may arrive twice
SQS delivers at least once. Workers act only on records still marked as processing, save results in one transaction, and the gateway ignores a repeated tool request. After three failures the user sees an error, the message moves to a dead-letter queue, and an alarm fires.

### Budgets can overshoot slightly
The daily limit is checked before each call. Calls that start together can each pass, so spending can exceed the limit by the cost of those calls. A strict limit would need a reservation step, which is not worth it at $5 a day.

### Migrations run before the rollout
A job migrates first, and a failure stops the release with the old version still serving. Old pods keep running meanwhile, so each migration must work with the previous version: add first, remove in a later release.
