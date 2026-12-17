import os
from sqlalchemy import create_engine, event, MetaData, Table, Column, String, Integer, BigInteger, Text, JSON, UniqueConstraint, Index, select, text
from sqlalchemy.engine import URL, make_url
from contextlib import contextmanager
from hashlib import sha256
from sqlalchemy.pool import StaticPool

metadata = MetaData()

def entity(name, *cols, constraints=()):
    return Table(name, metadata, Column("tenant", String(64), primary_key=True),
                 Column("id", String(80), primary_key=True), *cols, *constraints)

users = Table("users", metadata, Column("email", String(200), primary_key=True),
    Column("tenant", String(64), nullable=False), Column("name", String(100), nullable=False),
    Column("role", String(20), nullable=False), Column("password_hash", Text, nullable=False))
contracts = entity("contracts", Column("client", String(120), nullable=False), Column("project", String(120), nullable=False),
    Column("service", String(100), nullable=False), Column("description", Text, nullable=False),
    Column("rate_cents", BigInteger, nullable=False), Column("effective_from", String(10), nullable=False),
    Column("effective_to", String(10)), Column("currency", String(3), nullable=False),
    Column("version", Integer, nullable=False))
activities = entity("activities", Column("contract_id", String(80), nullable=False),
    Column("service", String(100), nullable=False), Column("description", Text, nullable=False),
    Column("date", String(10), nullable=False), Column("minutes", Integer, nullable=False),
    Column("approved", Integer, nullable=False), Column("po_ref", String(100)))
invoices = entity("invoices", Column("activity_id", String(80), nullable=False),
    Column("period", String(7), nullable=False), Column("amount_cents", BigInteger, nullable=False),
    Column("currency", String(3), nullable=False), Column("invoice_ref", String(100), nullable=False))
runs = entity("runs", Column("period", String(7), nullable=False), Column("fingerprint", String(64), nullable=False),
    Column("created_at", String(40), nullable=False), Column("created_by", String(200), nullable=False),
    Column("summary", JSON, nullable=False), constraints=(UniqueConstraint("tenant","period","fingerprint"),))
cases = entity("cases", Column("run_id", String(80), nullable=False), Column("period", String(7), nullable=False),
    Column("kind", String(40), nullable=False), Column("client", String(120), nullable=False),
    Column("project", String(120), nullable=False), Column("activity_id", String(80), nullable=False),
    Column("expected_cents", BigInteger), Column("billed_cents", BigInteger, nullable=False),
    Column("delta_cents", BigInteger), Column("risk_score", Integer, nullable=False),
    Column("status", String(24), nullable=False), Column("revision", Integer, nullable=False),
    Column("assignee", String(200)), Column("evidence", JSON, nullable=False),
    Column("created_at", String(40), nullable=False), Column("updated_at", String(40), nullable=False),
    constraints=(UniqueConstraint("tenant","run_id","activity_id"),))
audit = entity("audit", Column("timestamp", String(40), nullable=False),
    Column("actor", String(200), nullable=False), Column("action", String(60), nullable=False),
    Column("target", String(200), nullable=False), Column("details", JSON, nullable=False))
deployment_settings = Table("deployment_settings", metadata, Column("key", String(64), primary_key=True), Column("value", String(64), nullable=False))
Index("ix_cases_lookup", cases.c.tenant, cases.c.run_id, cases.c.status)
Index("ix_activity_date", activities.c.tenant, activities.c.date)
Index("ix_invoice_period", invoices.c.tenant, invoices.c.period)
Index("ix_audit_time", audit.c.tenant, audit.c.timestamp)

def database_url(explicit=None):
    """Build a URL without interpreting reserved characters in DB_PASSWORD."""
    if explicit: return make_url(explicit)
    if os.environ.get("DATABASE_URL"): return make_url(os.environ["DATABASE_URL"])
    if os.environ.get("DB_HOST"):
        password = os.environ.get("DB_PASSWORD", "")
        if os.environ.get("DEMO_MODE", "true").lower() == "false" and password in ("", "local-demo-only"):
            raise RuntimeError("Private deployment requires a non-demo database password")
        return URL.create("postgresql+psycopg", username=os.environ.get("DB_USER", "scopeledger"),
            password=password, host=os.environ["DB_HOST"], port=int(os.environ.get("DB_PORT","5432")),
            database=os.environ.get("DB_NAME","scopeledger"))
    return make_url("sqlite:///./scopeledger.db")


def make_engine(url=None):
    url = database_url(url)
    sqlite = url.get_backend_name() == "sqlite"
    opts = {"pool_pre_ping": True}
    if sqlite:
        opts["connect_args"] = {"check_same_thread": False, "timeout": 20}
        if url.database == ":memory:": opts["poolclass"] = StaticPool
    engine = create_engine(url, **opts)
    if sqlite:
        @event.listens_for(engine, "connect")
        def setup(conn, record):
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=20000")
            conn.execute("PRAGMA journal_mode=WAL")
    return engine


def advisory_key(tenant):
    return int.from_bytes(sha256(("scopeledger:tenant:" + tenant).encode()).digest()[:8], "big", signed=True)


def serialize_tenant(conn, tenant):
    # One write lock per tenant. PostgreSQL releases it automatically on commit/rollback.
    if conn.dialect.name == "postgresql":
        conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key":advisory_key(tenant)})


@contextmanager
def write_scope(engine, tenant):
    """Serialize tenant mutation paths, including contract imports and snapshots."""
    with engine.connect() as conn, conn.begin():
        if conn.dialect.name == "sqlite":
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        serialize_tenant(conn, tenant)
        yield conn


def rows(conn, table, tenant):
    return [dict(r) for r in conn.execute(select(table).where(table.c.tenant == tenant)).mappings()]
