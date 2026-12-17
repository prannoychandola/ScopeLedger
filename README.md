# ScopeLedger

**Enterprise contract-to-invoice revenue assurance for IT services and consulting firms.**

ScopeLedger reconciles approved work, effective-dated commercial rates and recorded invoices. It identifies billing discrepancies, attaches source evidence, ranks eligible findings using a local anomaly model and supports independent investigation, approval and resolution.

This repository is a **working, deployed-locally v1 product foundation** with a synthetic demonstration dataset, not an audited production system or evidence of a real paying customer.

## Quick start (recommended: Docker Desktop)

1. Install Docker Desktop with Docker Compose.
2. Extract this archive and open a terminal in the `scopeledger` directory.
3. Run:

```bash
docker compose up --build
```

4. Open **http://localhost:8000**. Open **http://localhost:8000/docs** for interactive API documentation.

Compose configures a PostgreSQL 16 database and the Python API with a built React frontend. It binds to localhost, not a public interface. Docker/PostgreSQL configuration is included but was **not runtime-tested in the build environment** (Docker was unavailable).

### Alternative local installation — Windows PowerShell

Requires Python 3.12 and Node.js 22+.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements-dev.txt
cd frontend
npm ci
npm run build
cd ..
$env:PYTHONPATH = "backend"
python -m uvicorn scopeledger.api:app --host 127.0.0.1 --port 8000
```

If script execution policy prevents activation, invoke `.venv\Scripts\python.exe` directly instead. For Linux/macOS use `python3 -m venv .venv`, `source .venv/bin/activate`, and `PYTHONPATH=backend python -m uvicorn scopeledger.api:app --host 127.0.0.1 --port 8000`. Local mode creates a persistent SQLite database in the project root. Run the server from the root so the built frontend is served by FastAPI.

### Demo accounts

| Role | Email | Password |
|---|---|---|
| Analyst | analyst@scopeledger.local | ScopeDemo!123 |
| Reviewer | reviewer@scopeledger.local | ScopeDemo!123 |
| Administrator | admin@scopeledger.local | ScopeDemo!123 |

**Demo accounts are intentionally public. Never expose this mode to the public internet or upload confidential data.** Sign in as an analyst to investigate a case, then sign out and sign in as a reviewer to independently confirm or dismiss it. Admin can provision local analyst/reviewer accounts.

### Demo walkthrough

1. Select November 2026: the synthetic seed contains 48 activity records, 44 invoice lines, 15 exceptions and $3,022.84 in potential (not realized) revenue leakage.
2. Click **Run reconciliation**. Re-running identical source data reuses the existing snapshot rather than generating duplicate cases.
3. Open **Exception workbench**, filter for unbilled work, and inspect an evidence drawer.
4. Click **Investigate evidence**. The local LangGraph graph collects actual evidence, performs TF-IDF term retrieval and returns a deterministic recommended next step.
5. Start review and document your reasoning. Sign in as reviewer to confirm or dismiss the finding; record a resolution reference only after actual business remediation.
6. In **Data workspace**, download sample CSV files and import contract, activity and invoice examples. Imported December records appear in the period selector. Run reconciliation to evaluate them.
7. Inspect **Model evaluation** and **Audit trail**. Export the exception CSV for downstream review.

No invoice, credit or payment is transmitted. Recorded resolution is a human-entered reference, not bank-verified recovery.

## Implemented functionality

- Multi-tenant scoped access, password hashing, signed expiring sessions, three roles and admin account provisioning.
- Immutable source IDs, typed atomic CSV imports, idempotent identical reimports and effective-dated rate-card checks.
- Deterministic integer-cent reconciliation with Decimal half-up rounding.
- Exceptions: unbilled work, underbilling, overbilling, repeated invoice references, scope mismatch, missing approval, missing PO, missing/ambiguous contract version, orphan invoice and currency mismatch.
- Read-only evidence snapshots for cases; stable run fingerprints; independent approval, optimistic revisions and recorded resolution.
- Local Isolation Forest anomaly ranking, fixed-seed evaluation on independent synthetic holdout, TF-IDF similarity and bounded LangGraph investigation.
- Dashboard, searchable workbench, evidence drawers, contract register, CSV imports and exports, model evaluation and audit trail.
- Prometheus HTTP request/latency metrics at `/metrics`, database health endpoint, Dockerfile, Compose and GitHub Actions CI configuration.

## Architecture

```text
React + TypeScript (Vite) ── same-origin HTTP ── FastAPI
                                              │
                        ┌─────────────────────┴────────────────────┐
                        │                                          │
               Authentication & RBAC                     Typed CSV ingest
                        │                                          │
                        └──────────────────┬───────────────────────┘
                                           │
                                SQLAlchemy + database
                              SQLite local / PostgreSQL target
                                           │
                            Deterministic reconciliation engine
                          exact cents / effective-date contracts
                                           │
                   ┌───────────────────────┴────────────────────────┐
                   │                                                │
            Immutable run snapshot                            Isolation Forest
            Evidence-linked cases                             ranking index only
                   │
        Read-only LangGraph investigation
         Evidence → TF-IDF retrieval → next action
                   │
            Human review & approval
                   │
          Audit log / CSV export
```

The modular monolith avoids distributed transaction complexity while enabling clear separation of financial rules, security, persistence and intelligence. The backend uses FastAPI's threadpool for synchronous SQLAlchemy and model execution. There is no hidden Celery/Redis worker or queue yet.

### Data model and rules

Source records comprise contracts, approved activity records (duration in minutes), and invoice lines tied to activity IDs. Contract IDs have a `BASE@version` format; activities point to the base contract ID. Contract selection uses inclusive effective dates. An absent or ambiguous contract, unknown service, unapproved work or missing PO results in a nonmonetized review rather than guessed entitlement.

Money is stored in integer USD cents. Expected charge equals hourly rate times approved minutes divided by 60, rounded once at the activity level. V1 supports USD time-and-materials lines only, no discounts, tax, FX, retainer caps, credits, fixed-fee milestones or accounting reconciliation of aggregate invoices.

### Machine learning and AI

- **Isolation Forest:** trained on 1,200 generated normal records using a fixed seed; 400 holdout records (320 normal, 80 injected anomalies) generated separately. Features: log expected charge, log duration and normalized signed billing variance.
- **Model risk index:** monotonic bounded mapping of anomaly decision score; not calibrated probability. Unknown expected charges have no meaningful ML ranking and display no score. Deterministic rules create the findings regardless of ML.
- **NLP:** TF-IDF unigram/bigram cosine similarity on same-client contract/service descriptions. Similarity supports evidence retrieval only; it is not legal interpretation.
- **LangGraph:** a three-step local read-only graph. It does not make an LLM call, post invoices, or infer approval. A later client-specific LLM adapter could extract structured SOW terms with explicit validation; that feature is not implemented in v1.

The synthetic evaluation produced precision **0.741**, recall **0.500**, F1 **0.597** and ROC-AUC **0.958**. Recall is insufficient for autonomous detection; only half of injected anomalies were detected at the selected threshold. This is why the deterministic rule engine is authoritative. No benchmark establishes performance on real-world customer transactions. See `docs/benchmark-results.json` for exact results.

## Testing and benchmark

```bash
python -m pip install -r backend/requirements-dev.txt
python -m pytest
```

From repository root:

```bash
PYTHONPATH=backend python scripts/benchmark.py
```

On PowerShell use `$env:PYTHONPATH="backend"` then `python scripts/benchmark.py`.

The 32 automated tests cover rounding, mismatch classification, unsupported scope and approval states, versioning, duplicate references, fingerprint stability, ML metrics, evidence provenance, login, role enforcement, stale revision handling, tenant isolation, CSV imports, repeated runs, export and admin account creation. The TypeScript compile and Vite production build passed. A real Chromium smoke test passed sign-in, dashboard, exception investigation, review initiation, model evaluation, sample import and audit log, with no JS page errors. Optional script: `scripts/browser_smoke.py` (requires Playwright and a browser, and a fresh demo database).

Pure-engine benchmark on 1,000, 10,000 and 50,000 synthetic activities measured ~0.010 s, 0.095 s and 0.457 s median respectively on the build environment. These timings exclude persistence, HTTP, imports, ML, concurrency, and rendering. Do not quote them as production service throughput.

## API reference

| Method | Path | Purpose |
|---|---|---|
| POST | /api/login | Obtain bearer session |
| GET | /api/me | Current account |
| GET | /api/periods | Available source periods |
| GET | /api/dashboard?period=2026-11 | Latest snapshot and KPIs |
| POST | /api/reconcile | Idempotent snapshot creation |
| GET | /api/cases?period=2026-11 | Case list |
| GET | /api/cases/{id} | Evidence and case history |
| POST | /api/cases/{id}/investigate | Read-only assistance |
| POST | /api/cases/{id}/transition | Version-checked state transition |
| GET | /api/data/{dataset} | Tenant-scoped source data |
| POST | /api/import | Validated CSV import |
| GET | /api/export?period=2026-11 | Case export |
| GET | /api/model | Synthetic evaluation |
| GET | /api/audit | Recent audit events |
| GET/POST | /api/users | Local team accounts (admin only) |
| GET | /api/health | Database health |
| GET | /metrics | Prometheus metrics |

## Production-readiness boundaries

For a private local installation with no seeded data, set DEMO_MODE=false, a random SESSION_SECRET (32+ chars), ADMIN_EMAIL, ADMIN_PASSWORD (12+ chars), and a database connection. Use a fresh database. For deployment beyond a local environment:

- Use TLS, trusted reverse proxy, firewall restrictions and enterprise identity/SSO or hardened authentication (rate limiting, rotation, account recovery, token revocation, MFA).
- Add migration tooling, tested backup/restore, retention, anomaly monitoring/alerting, immutable/signed audit export and external security assessment.
- Implement genuine ERP/PSA integration adapters with retries and contract tests. CSV is the only implemented data connector.
- Add durable background jobs, pagination, snapshot consistency and targeted PostgreSQL concurrency/load tests. Initial schema creation is automatic, not a migration strategy.
- Implement source revisions/supersession and per-run history UI. Imports are append-only: a changed record ID is rejected; new snapshots generate new case IDs. Historical review remains in the audit trail but is not reconciled into the new snapshot automatically.
- Support structured contract onboarding with human-reviewed document extraction, amendments, accounting-specific rate/tax/credit rules and data validation against a customer's actual policies.
- Add client-specific labelled datasets, holdout evaluation, drift monitoring and threshold selection.
- Realize recoveries only with independently verified accounting evidence. This MVP tracks workflow references, not actual cash receipt.

**Never treat synthetic figures as validated client outcomes.** No real client deployment, paid contract, live accounting integration, public URL or security certification is claimed.

## Repository structure

```text
backend/scopeledger/    FastAPI, database schema, rules, auth, ML, graph and seed
frontend/              React/TypeScript UI and Vite
tests/                 Unit, API and isolation tests
scripts/               Benchmark and optional browser smoke test
docs/                  Benchmark results and engineering interview guide
Dockerfile             Single-image app build
compose.yaml           Local PostgreSQL + application
.github/workflows/     CI configuration
```
