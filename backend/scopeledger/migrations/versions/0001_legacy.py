"""Baseline v1 schema, including adoption of existing v1 databases."""

from alembic import op
from sqlalchemy import inspect
revision = "0001_legacy"
down_revision = None
branch_labels = None
depends_on = None

from sqlalchemy import MetaData, Table, Column, String, Integer, BigInteger, Text, JSON, UniqueConstraint, Index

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
    Column("target", String(100), nullable=False), Column("details", JSON, nullable=False))
Index("ix_cases_lookup", cases.c.tenant, cases.c.run_id, cases.c.status)
Index("ix_activity_date", activities.c.tenant, activities.c.date)
Index("ix_invoice_period", invoices.c.tenant, invoices.c.period)
Index("ix_audit_time", audit.c.tenant, audit.c.timestamp)

def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    expected = set(metadata.tables)
    present = expected.intersection(inspector.get_table_names())
    if not present:
        metadata.create_all(bind)
        return
    if present != expected:
        raise RuntimeError("Incomplete legacy ScopeLedger schema; restore a complete backup before migration")
    for name, table in metadata.tables.items():
        actual = {c["name"] for c in inspector.get_columns(name)}
        if actual != set(table.c.keys()):
            raise RuntimeError(f"Unexpected legacy schema for {name}; manual review required")
    # Compatible legacy tables already exist: record the baseline without destructive recreation.

def downgrade():
    raise RuntimeError("Baseline downgrade prohibited; use a verified backup")
