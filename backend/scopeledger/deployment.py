"""Fail-closed database mode checks for fresh and migrated workspaces."""
from sqlalchemy import select, insert
from .db import metadata, deployment_settings, serialize_tenant
from .seed import DEMO_TENANT

def enforce_mode(conn, demo):
    expected="demo" if demo else "private"
    serialize_tenant(conn, "__deployment_mode__")
    current=conn.execute(select(deployment_settings.c.value).where(deployment_settings.c.key=="mode")).scalar_one_or_none()
    if current is None:
        # Legacy databases have no marker. Inspect all tenant-scoped data, not only the users table.
        tenants=set()
        for table in metadata.tables.values():
            if "tenant" in table.c:
                tenants.update(conn.execute(select(table.c.tenant).distinct()).scalars())
        if DEMO_TENANT in tenants and tenants-{DEMO_TENANT}:
            raise RuntimeError("Mixed legacy demo/private tenants: restore a verified separate database")
        inferred=("demo" if DEMO_TENANT in tenants else "private") if tenants else expected
        if inferred!=expected:
            raise RuntimeError("Database mode mismatch; use a fresh database or the original DEMO_MODE")
        conn.execute(insert(deployment_settings).values(key="mode",value=expected))
    elif current!=expected:
        raise RuntimeError("Database mode mismatch; use a separate database for demo and private deployments")
