"""Widen audit target to support all allowed email lengths and add mode marker."""
from alembic import op
import sqlalchemy as sa

revision="0002_hardening"
down_revision="0001_legacy"
branch_labels=None
depends_on=None

def upgrade():
    with op.batch_alter_table("audit") as batch:
        batch.alter_column("target",existing_type=sa.String(100),type_=sa.String(200),existing_nullable=False)
    op.create_table("deployment_settings",sa.Column("key",sa.String(64),primary_key=True),
                    sa.Column("value",sa.String(64),nullable=False))

def downgrade():
    raise RuntimeError("Downgrade could truncate existing audit targets; restore verified backup instead")
