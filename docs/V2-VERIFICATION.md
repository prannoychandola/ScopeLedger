# ScopeLedger v2 — engineering verification

18 December 2026. All input data is synthetic. The v1 verification is retained separately.

| Check | Result |
|---|---|
| Python regression suite (SQLite) | 52 passed; 1 PostgreSQL-only test skipped |
| Real local PostgreSQL API and concurrency suite | 20 passed, including a simultaneous import and revision-update test |
| TypeScript / Vite production build | Passed |
| Chromium browser smoke test | Passed, including dashboard, review workflow, audit, contract extraction and reviewed CSV export; no JavaScript errors |
| Private/demo deployment guard | Both direction switches are blocked; legacy mode inference and migration are tested |
| Long account identifier | Migration widens audit target; regression covers a 200-character email |
| Reconciliation review stability | Unrelated contracts do not invalidate the snapshot; unchanged findings retain review state, changed evidence requires a review, and stale snapshot edits are rejected |
| External LLM adapter | Mocked structured response, provider-disabled and consent checks passed; no live OpenAI request |
| Container build / restart | Passed in GitHub Actions against PostgreSQL 16. The app built, authenticated, updated a case, restarted app and database services, and verified the case revision, status and audit record persisted. |
| GitHub Actions (merged v2) | Quality, PostgreSQL and Compose jobs all succeeded ([run #5](https://github.com/prannoychandola/ScopeLedger/actions/runs/50149660619)). |

The external provider is off by default. Contract extraction is a draft-only workflow; it checks literal evidence, validates fields, and does not import or approve contracts. Evidence presence is not proof of legal correctness. The parser supports a single USD hourly rate card with explicit date formats; PDF/OCR and complex amendments are out of scope.

For existing v1 installs, back up the database before the automatic Alembic upgrade. Keep demo and private databases separate. Before handling client data, validate backups, threat model, privacy, user identity, shared rate limiting and load behavior. No production security certification, customer adoption, live accounting integration or actual revenue recovery is claimed.

The v1 synthetic model evaluation is unchanged. Its scores are not calibrated probabilities or evidence of business impact. The v1 engine timings are historical and do not measure v2 throughput.
