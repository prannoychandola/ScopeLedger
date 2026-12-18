# Hosted ScopeLedger sandbox

The separate `Dockerfile.public` uses the same FastAPI, React, reconciliation,
Isolation Forest, TF-IDF, LangGraph, local contract extraction and review code as
the normal application. Public mode fails closed outside demo mode and ignores
configured database credentials; each process starts a fresh temporary SQLite
database. Do not use this container for real data.

In the public sandbox, use the prefilled analyst or reviewer credentials.
Each browser receives a signed, HTTPS-only, HttpOnly sandbox cookie. Login
creates a separate tenant containing generated contracts, activities,
invoices, findings, and two independent role identities. The bearer
token alone cannot access another browser's tenant. Sign out and sign in as
the reviewer in the same browser to exercise a genuine server-side independent
review, including revision checks and the audit trail.

A session expires after one hour or on a service restart. A bounded maximum
of 24 active workspaces and process-local rate limits protect the free service.
Expired workspaces are removed on subsequent login. Account provisioning, CSV
import, arbitrary reconciliation periods and external LLM calls are blocked.
Never enter confidential data, real contract text or personal information.
Local deterministic contract extraction accepts fictional examples only by
usage policy; no external provider is enabled.

Deploy as a **free** Render Docker web service, using `Dockerfile.public` and
`/api/health` on port 10000. No database service, API key or persistent disk
is needed. A free instance can sleep, restart and exhaust the workspace's
included usage. The existing GitHub Pages demo remains available immediately.
The full private/local PostgreSQL deployment and admin/import workflows are
unchanged; see the main README.

Verification: local Python regression suite 53 passed, 1 PostgreSQL-only test
skipped; the added integration test exercises distinct browsers, denied
cross-browser bearer and case access, separate role transitions, restricted
admin/import access and idempotent reconciliation. The TypeScript/Vite
production build passed. This is a portfolio sandbox, not production security
certification.
