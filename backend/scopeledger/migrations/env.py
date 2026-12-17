"""Alembic environment: use the application connection for in-memory and persistent databases."""
from alembic import context
from scopeledger.db import metadata, make_engine

config = context.config

def migrate(connection):
    context.configure(connection=connection,target_metadata=metadata,render_as_batch=connection.dialect.name=="sqlite",
                      compare_type=True)
    with context.begin_transaction():
        context.run_migrations()

if context.is_offline_mode():
    raise RuntimeError("Offline SQL generation unsupported for legacy-schema adoption")
else:
    external=config.attributes.get("connection")
    if external is not None:
        migrate(external)
    else:
        engine=make_engine()
        with engine.connect() as connection:
            migrate(connection)
        engine.dispose()
