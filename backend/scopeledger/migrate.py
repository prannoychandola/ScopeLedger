"""Apply versioned migrations. Existing v1 data is adopted without dropping tables."""
from pathlib import Path
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from .db import make_engine

def upgrade_database(engine):
    config=Config()
    config.set_main_option("script_location",str(Path(__file__).parent/"migrations"))
    with engine.connect() as conn, conn.begin():
        # Only one startup migration may execute at a time on PostgreSQL.
        if conn.dialect.name=="postgresql":
            conn.execute(text("SELECT pg_advisory_xact_lock(68350019475)"))
        elif conn.dialect.name=="sqlite":
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        config.attributes["connection"]=conn
        command.upgrade(config,"head")

if __name__=="__main__":
    engine=make_engine()
    try:upgrade_database(engine)
    finally:engine.dispose()
