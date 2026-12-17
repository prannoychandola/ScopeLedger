# ScopeLedger

**Enterprise contract-to-invoice revenue assurance for IT services and consulting firms.**

ScopeLedger reconciles approved work, effective-dated commercial rates and recorded invoices. It identifies billing discrepancies, attaches source evidence, ranks eligible findings using a local anomaly model and supports independent investigation, approval and resolution.

ScopeLedger v2 is a working, tested product foundation using a synthetic demonstration dataset. It is not an audited production system or evidence of a paying customer.

**Verification:** 52 regression tests passed (one PostgreSQL-only test skipped in the SQLite run), 20 PostgreSQL integration tests passed, and the production frontend, Chromium workflow and Docker Compose persistence checks succeeded. [GitHub Actions verification](https://github.com/prannoychandola/ScopeLedger/actions/runs/50149660619) · [Detailed verification](docs/V2-VERIFICATION.md).

## Quick start (recommended: Docker Desktop)

1. Install Docker Desktop with Docker Compose.
2. Clone the repository or extract its archive, then open a terminal in the repository root.
3. Run:

```bash
docker compose up --build
```

4. Open **http://localhost:8000**. Open **http://localhost:8000/docs** for interactive API documentation.

Compose configures a PostgreSQL 16 database and the Python API with a built React frontend. It binds to localhost, not a public interface. PostgreSQL API and concurrent-write tests have run against a local PostgreSQL server. GitHub Actions successfully built and started the Docker Compose deployment, exercised an authenticated review transition, restarted the services and verified that the updated review and audit history persisted in PostgreSQL.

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
7. Open **Contract intelligence** to extract a single rate-card draft from the sample contract. Inspect each source quote, enter a new versioned contract ID and confirm the review before exporting CSV; import it separately through Data workspace.
8. Inspect **Model evaluation** and **Audit trail**. Export the exception CSV for downstream review.

No invoice, credit or payment is transmitted. Recorded resolution is a human-entered reference, not bank-verified recovery.

## Implemented functionality

- Multi-tenant scoped access, password hashing, signed expiring sessions, three roles and admin account provisioning.
- Immutable source IDs, typed atomic CSV imports, idempotent identical reimports and effective-dated rate-card checks.
- Deterministic integer-cent reconciliation with Decimal half-up rounding.
- Exceptions: unbilled work, underbilling, overbilling, repeated invoice references, scope mismatch, missing approval, missing PO, missing/ambiguous contract version, orphan invoice and currency mismatch.
- Read-only evidence snapshots, relevance-aware fingerprints, unchanged-case review carry-forward, independent approval, optimistic revisions and recorded resolution.
- Alembic schema migrations, persistent deployment-mode guard, serialized tenant writes, bounded local login throttling and audit IDs sized for long account addresses.
- Evidence-linked contract draft extraction, local structured parser by default, optional explicitly consented LLM provider, and human-reviewed CSV export.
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
                              SQLite local / PostgreSQL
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

Money is stored in integer USD cents. Expected charge equals hourly rate times approved minutes divided by 60, rounded once at the activity level. The current product supports USD time-and-materials lines only, no discounts, tax, FX, retainer caps, credits, fixed-fee milestones or accounting reconciliation of aggregate invoices.

### Machine learning and AI

- **Isolation Forest:** trained on 1,200 generated normal records using a fixed seed; 400 holdout records (320 normal, 80 injected anomalies) generated separately. Features: log expected charge, log duration and normalized signed billing variance.
- **Model risk index:** monotonic bounded mapping of anomaly decision score; not calibrated probability. Unknown expected charges have no meaningful ML ranking and display no score. Deterministic rules create the findings regardless of ML.
- **NLP:** TF-IDF unigram/bigram cosine similarity on same-client contract/service descriptions. Similarity supports evidence retrieval only; it is not legal interpretation.
- **LangGraph:** a three-step local read-only graph. It does not make an LLM call, post invoices, or infer approval. A separate v2 contract-intelligence workflow extracts a single rate card from pasted text. The local parser needs explicit labelled fields; an optional OpenAI adapter can propose structured fields from unstructured text. Both require literal evidence, validate rate/date formats and abstain on missing or unsupported fields. Human review is mandatory before export, and imports are separately validated. No legal interpretation or automatic posting is performed.

The v1 synthetic evaluation of the unchanged ML model produced precision **0.741**, recall **0.500**, F1 **0.597** and ROC-AUC **0.958**. Recall is insufficient for autonomous detection; only half of injected anomalies were detected at the selected threshold. This is why the deterministic rule engine is authoritative. No benchmark establishes performance on real-world customer transactions. See `docs/benchmark-results.json` for exact results.

### Optional external contract extraction

The default local parser requires no API key or network connection. To enable the external provider, set `ALLOW_EXTERNAL_CONTRACT_AI=true`, `OPENAI_API_KEY` and `OPENAI_MODEL` (a Responses API model supporting strict structured output) in environment variables (or a local, untracked `.env` for Compose). The UI also requires explicit consent on each external request. The submitted contract text is sent to the provider; use approved data and review provider policies first. The app does not persist raw contract text; the extraction audit event records provenance, not the text. The provider integration is mock-tested; a real credentialed call has not been performed.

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

### Verified v2 results (18 December 2026)

| Check | Result |
|---|---|
| Python regression suite (SQLite) | 52 passed, 1 PostgreSQL-specific skip |
| PostgreSQL API and concurrent-write suite | 20 passed |
| TypeScript and Vite production build | Passed |
| Chromium browser workflow | Passed; no JavaScript errors |
| GitHub Actions quality, PostgreSQL and Compose jobs | All passed on the merged v2 release ([run #5](https://github.com/prannoychandola/ScopeLedger/actions/runs/50149660619)) |
| Docker Compose persistence | Passed; reviewed case and audit record survived service restart |
| Optional external LLM | Mock-tested with validated structured outputs; no live API call |

The test suite includes migration, deployment-mode isolation, unchanged-case review preservation, stale updates, concurrent PostgreSQL writes and contract-extraction validation. Browser smoke tests require Playwright, a Chromium browser and a fresh demo database. See [v2 verification](docs/V2-VERIFICATION.md) for detailed results and limitations.

The historical v1 pure-engine benchmark on 1,000, 10,000 and 50,000 synthetic activities measured ~0.010 s, 0.095 s and 0.457 s median respectively on the build environment. These timings exclude persistence, HTTP, imports, ML, concurrency, and rendering. Do not quote them as production service throughput.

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
| GET | /api/contract-intelligence/config | Provider availability |
| POST | /api/contract-intelligence/extract | Evidence-linked draft extraction |
| GET | /api/audit | Recent audit events |
| GET/POST | /api/users | Local team accounts (admin only) |
| GET | /api/health | Database health |
| GET | /metrics | Prometheus metrics |

## Production-readiness boundaries

For a private local installation with no seeded data, set DEMO_MODE=false, a random SESSION_SECRET (32+ chars), ADMIN_EMAIL, ADMIN_PASSWORD (12+ chars), and a database connection. Use a fresh database. Demo and private databases are deliberately not interchangeable. For an existing same-mode v1 database, back it up, stop the old app, and start v2; Alembic upgrades a compatible v1 schema in place. Do not delete or repurpose a data volume to bypass the mode guard. Test restoration before client use.

For deployment beyond a local environment:

- Use TLS, trusted reverse proxy, firewall restrictions and enterprise identity/SSO or hardened shared authentication (distributed rate limiting, rotation, account recovery, token revocation, MFA).
- Add tested backup/restore, retention, anomaly monitoring/alerting, immutable/signed audit export and external security assessment.
- Implement genuine ERP/PSA integration adapters with retries and contract tests. CSV is the only implemented data connector.
- Add durable background jobs, pagination, larger concurrent load tests and distributed operational monitoring. Use one startup worker while the database is being upgraded.
- Implement source revisions/supersession and per-run history UI. Imports are append-only: a changed record ID is rejected; unchanged case evidence retains prior review/assignment in the latest snapshot, while changed cases require a new review.
- Extend draft extraction to PDFs, complex amendments, accounting-specific rate/tax/credit rules and data validation against a customer's actual policies. Real provider accuracy has not yet been evaluated.
- Add client-specific labelled datasets, holdout evaluation, drift monitoring and threshold selection.
- Realize recoveries only with independently verified accounting evidence. This MVP tracks workflow references, not actual cash receipt.

**Never treat synthetic figures as validated client outcomes.** No real client deployment, paid contract, live accounting integration, public URL or security certification is claimed.

## Repository structure

```text
backend/scopeledger/    FastAPI, database schema, rules, auth, ML, graph and seed
frontend/              React/TypeScript UI and Vite
backend/scopeledger/migrations/  Alembic schema history
tests/                 Unit, API, migration and isolation tests
scripts/               Benchmark and optional browser smoke test
docs/                  Benchmark results and engineering interview guide
Dockerfile             Single-image app build
compose.yaml           Local PostgreSQL + application
.github/workflows/     CI configuration
```
