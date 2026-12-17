# ScopeLedger — explain and defend the implementation

This is a study guide, not a claim of personal independent implementation. Review the source, reproduce the tests, make your own modifications, and accurately describe which work was done with AI coding assistance. Never claim a production client, real financial recovery, a live production database or unimplemented features. This guide documents the original v1 design; see the README and V2-VERIFICATION.md for newer migration, concurrency, review-preservation and contract-extraction behavior.

## Thirty-second explanation

ScopeLedger is a contract-to-invoice revenue assurance application for IT services companies. It imports versioned contract rates, approved work records, and invoice lines, then deterministically reconciles contractual charges with invoices to create evidence-linked exceptions. A local Isolation Forest ranks monetary anomalies, TF-IDF retrieves related contract terms and a bounded LangGraph workflow suggests investigative steps. Human analysts investigate and independent reviewers authorize decisions. The React interface presents findings and audit evidence. The demo is synthetic and I can reproduce its evaluation and tests.

## Questions to prepare

**What is the hardest architectural decision?**  
Separate financial truth from ML ranking. The same approved minutes and effective-dated rate always produce the same integer-cent expected value. ML scores do not create entitlement or decide correctness. This prevents false negatives in the anomaly detector from suppressing legitimate reconciliation exceptions.

**Why a modular monolith?**  
The workflow needs a coherent transaction boundary for source import, snapshot case creation, and audit writes. A monolith minimizes network and distributed consistency complexity initially. The reconciliation and investigation modules have explicit boundaries, which make worker extraction a later option once measured load warrants it.

**How do you demonstrate data leakage prevention?**  
Synthetic normal training rows are generated with seed 42. Holdout normal and injected anomalous data use independent seeds 515 and 998. No holdout fit occurs. However, this is synthetic, not real customer or temporal generalization evidence; an actual pilot should split by client and time as appropriate and preserve future information boundaries.

**What did performance look like?**  
The stored benchmark results show precision around 0.741 and recall 0.500 at the chosen Isolation Forest threshold; F1 ~0.597 and ROC-AUC ~0.958. High ranking AUC does not imply good default-threshold recall. This is why the anomaly score supports prioritization, never the accounting decision. Evaluate PR-AUC and tune a threshold against reviewer workload on a separate validation set when real data exists.

**What is the difference between agentic orchestration and generative AI?**  
The implemented graph is bounded and deterministic; evidence collection, lexical retrieval and recommendation are nodes in LangGraph. This is a workflow, not a free-running LLM agent. There is no LLM API call or extracted PDF contract. This decision reduces ungrounded financial claims and external data exposure.

**How does the system prevent duplicates?**  
Each source ID is unique within a tenant. An exact replay of an import is skipped; changed content for the same ID is rejected instead of silently overwritten. A normalized, sorted input digest plus period and rules version uniquely identifies each run. Repeated inputs reuse the same snapshot. The unique database constraint prevents concurrent duplicate run commits.

**How do you avoid stale workflow changes?**  
Every case has a revision. The update condition matches tenant, case ID, and expected revision, allowing only one writer to advance a given revision. Conflicting requests receive HTTP 409. Approval is separate from the assigned investigator. Case update and audit log write occur in the same database transaction.

**What is the scope of tenant isolation?**  
Every API record query and mutation includes the authenticated tenant. Auth claims resolve the user from the database, rather than trusting a tenant in a request. Tests show a second tenant cannot read the first tenant's contracts or case. Production should add PostgreSQL row-level security or equivalent defense in depth and cross-tenant concurrency tests.

**How would you scale it?**  
Measure API latency, query timing, import rate, memory, review latency, and per-tenant load. Current snapshots run synchronously in the threadpool and load records in memory. Introduce scoped database pagination, streaming import validation, durable jobs and worker idempotency once bottlenecks are measured. Do not pretend pure-engine benchmarks measure API throughput.

**How would you validate a pilot?**  
Use consented historical records, document each applicable contract rule with the finance owner, verify independently adjudicated discrepancies, measure recall/precision and reviewer burden, compare reconciled amounts with downstream accounting evidence, and run in shadow mode before allowing exports for human approval.

## Metrics to be precise about

- 48 synthetic activity records in November, 44 invoice lines, 15 exception cases.
- $3,022.84 potential—not confirmed or recovered—revenue leakage for that month.
- 32 passing automated tests in the development environment.
- Synthetic 400-record independent holdout; 80 positives.
- Pure in-memory deterministic engine benchmark, not production loads.
- UI tested through a local real Chromium browser.
- Docker/PostgreSQL deployment files provided, not runtime-tested.
- No LLM integration, live ERP connector, public deployment or paying customer.

## Tasks you should do yourself before interviewing

1. Read engine.py and manually derive a test expected charge.
2. Change the implementation to add an effective-date gap test or a new disputed rate exception.
3. Import your own synthetic contract, work and invoice rows; explain resulting findings.
4. Perform an analyst/reviewer workflow and inspect the audit record.
5. Re-run the ML benchmark, vary the contamination parameter, and reason about tradeoffs.
6. Run the Docker deployment locally if Docker Desktop is installed, verify persistence, write down actual timing/limitations, and commit your own changes.

The project is a strong foundation for interviews only when you can reproduce and explain it. Claim what you implemented or verified personally, and be transparent about assisted code.
