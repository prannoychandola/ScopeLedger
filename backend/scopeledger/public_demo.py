"""Bounded, synthetic, browser-isolated hosted portfolio workspaces."""
import secrets
import time
from sqlalchemy import delete, insert, select
from fastapi import HTTPException
from .db import deployment_settings, metadata, users, write_scope
from .security import issue, subject, password_hash
from .seed import seed_data

COOKIE = "scopeledger_sandbox"
TTL = 3600
CAPACITY = 24
PERIODS = ("2026-09", "2026-10", "2026-11")
ROLES = {"analyst": "Alex Morgan", "reviewer": "Sam Rivera"}
DEMO_PASSWORD = "ScopeDemo!123"

def cookie_tenant(request, secret):
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    try:
        tenant = subject(token, secret)
    except HTTPException:
        return None
    if not isinstance(tenant, str) or not tenant.startswith("sandbox-") or len(tenant) != 40:
        return None
    return tenant

def sandbox_login(engine, request, data, secret, throttle, reconcile):
    role = data.email.casefold().split("@")[0]
    if role not in ROLES or data.email.casefold() != role + "@scopeledger.local" or not secrets.compare_digest(data.password.encode(), DEMO_PASSWORD.encode()):
        raise HTTPException(401, "Use the supplied analyst or reviewer demo account")
    tenant = cookie_tenant(request, secret)
    now = int(time.time())
    with write_scope(engine, "__public_sandbox__") as conn:
        active = {}
        for key, value in conn.execute(select(deployment_settings.c.key, deployment_settings.c.value).where(deployment_settings.c.key.like("sandbox-%"))):
            if int(value) > now:
                active[key] = int(value)
            else:
                for table in reversed(list(metadata.tables.values())):
                    if "tenant" in table.c:
                        conn.execute(delete(table).where(table.c.tenant == key))
                conn.execute(delete(deployment_settings).where(deployment_settings.c.key == key))
        if tenant not in active:
            ip = request.client.host if request.client else "unknown"
            throttle.check(("sandbox-allocation", ip), 6)
            if len(active) >= CAPACITY:
                raise HTTPException(503, "Demo workspaces are temporarily full; try the instant browser demo or retry later.")
            tenant = "sandbox-" + secrets.token_hex(16)
            active[tenant] = now + TTL
            conn.execute(insert(deployment_settings).values(key=tenant, value=str(active[tenant])))
            # Credentials are public by design; identity is bound to a signed browser cookie.
            hashed = password_hash(DEMO_PASSWORD)
            for account, name in ROLES.items():
                conn.execute(insert(users).values(email=f"{account}+{tenant}@scopeledger.local", tenant=tenant, name=name, role=account, password_hash=hashed))
            seed_data(conn, tenant)
            for period in PERIODS:
                reconcile(conn, tenant, period, "system@scopeledger.local")
        email = f"{role}+{tenant}@scopeledger.local"
        remaining = max(1, active[tenant] - int(time.time()))
    from fastapi.responses import JSONResponse
    result = JSONResponse({"token": issue(email, secret, ttl=remaining), "user": {"email": email, "tenant": tenant, "name": ROLES[role], "role": role}})
    result.set_cookie(COOKIE, issue(tenant, secret, ttl=remaining), max_age=remaining,
                      httponly=True, secure=True, samesite="strict", path="/api")
    return result
