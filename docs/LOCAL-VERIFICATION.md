# ScopeLedger v1 verification

Windows, 18 December 2026. All checks used synthetic data. Application code and deployment defaults were unchanged.

| Check | Result |
| --- | --- |
| Python 3.12, pip check and pytest | Dependencies consistent. All 32 tests passed with the original SQLite fixture. |
| PostgreSQL 16.16 on loopback | All 14 API tests passed using a temporary copy of the suite with only the database URL changed. After a database restart, November still had one resolved case and 14 open cases. |
| Frontend | npm ci, TypeScript and Vite passed. Vite ignored two lucide-react module directives. |
| Headless Chrome with Uvicorn and PostgreSQL | Sign-in, dashboard, investigation, review, model page, sample import and audit passed with zero page errors. |
| November 2026 | 48 activities, 44 invoice lines, 15 exceptions and $3,022.84 potential leakage, matching the guide. |
| Synthetic benchmark | Precision 0.741, recall 0.500, ROC-AUC 0.958. Median engine times were 0.0049, 0.0585 and 0.3397 seconds for 1k, 10k and 50k activities. These measurements exclude database and HTTP work. |
| Docker Compose 2.39.4 | Configuration validated. The Docker Engine named pipe was absent. Image build, container health, networking and named-volume persistence remain unverified. |

## Reproduced issues in priority order

1. **Demo logins survive a switch to private mode.** Start with a demo database, restart with demo disabled and a fresh session secret, and sign in using the documented demo administrator. Health reports private mode yet login succeeds and demo-tenant records remain accessible. No cross-tenant access was observed. Use a fresh private database as documented. Add a startup guard for incompatible database modes and test both directions.
2. **Unrelated contracts reset the current review queue.** Start a November review, import an unrelated contract effective in 2030 and reconcile November again. The summary stays identical but all 15 current cases show as open. The earlier review remains in history. The engine hashes every contract. Limit the fingerprint to relevant inputs while preserving detection of overlapping versions and gaps. Test review continuity before changing snapshot behavior.
3. **PostgreSQL rejects some valid account creations.** An administrator submitted a 110-character email and received HTTP 500. The API and users table allow 200 characters, while the audit target allows 100. PostgreSQL reported a varchar(100) overflow. Widen the audit target through a migration and cover boundary lengths on PostgreSQL.

## Remaining deployment checks

Use a Docker Engine host and a fresh Compose project name with synthetic data. Build with `docker compose -p scopeledgercheck up --build --wait`. Verify both health checks, sign in on loopback, record a review, restart the stack and verify the same case revision and audit trail. Use `docker compose -p scopeledgercheck down` to stop the stack without removing its volume. Test private startup separately with a fresh volume and generated credentials. Compose currently interpolates the password directly into the database URL, so include reserved URL characters in the connection test.
