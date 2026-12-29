"""Shared Alembic environment: each service keeps its tables and version history in its schema."""

from alembic import context
from sqlalchemy import text


def run() -> None:
    schema = context.config.attributes["schema"]
    with context.config.attributes["engine"].connect() as conn:
        conn.execute(text(f'SET search_path TO "{schema}", public'))
        conn.commit()
        context.configure(connection=conn, version_table_schema=schema)
        with context.begin_transaction():
            context.run_migrations()


def isolate_tenants(op, table: str) -> None:
    """Hide a table's rows from every tenant but the one set for the current transaction."""
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY tenant_isolation ON {table}"
        " USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
    )
