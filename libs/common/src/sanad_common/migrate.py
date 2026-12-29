"""Prepares a service's schema and login role, then runs its Alembic migrations.

    python -m sanad_common.migrate review /app/services/review/migrations

Migrations run as the database owner (ADMIN_DATABASE_URL). The service itself signs in with the
role in DATABASE_URL, which owns nothing, can only reach its own schema and is subject to
row-level security. Safe to run repeatedly and from several services at once.
"""

import os
import sys

from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy import Connection, create_engine, make_url

LOCK_ID = 72_632_301


def prepare(conn: Connection, schema: str, role: str, password: str) -> None:
    cur = conn.connection.cursor()
    names = {"schema": sql.Identifier(schema), "role": sql.Identifier(role)}
    cur.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK_ID,))
    cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
    cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,))
    verb = "ALTER" if cur.fetchone() else "CREATE"
    cur.execute(
        sql.SQL(verb + " ROLE {role} LOGIN PASSWORD {pw}").format(**names, pw=sql.Literal(password))
    )
    for statement in (
        "CREATE SCHEMA IF NOT EXISTS {schema}",
        "GRANT USAGE ON SCHEMA {schema} TO {role}",
        "ALTER DEFAULT PRIVILEGES IN SCHEMA {schema}"
        " GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {role}",
        "ALTER ROLE {role} SET search_path = {schema}, public",
    ):
        cur.execute(sql.SQL(statement).format(**names))


def migrate(schema: str, script_location: str, admin_url: str, app_url: str) -> None:
    app = make_url(app_url)
    engine = create_engine(admin_url)
    with engine.begin() as conn:
        prepare(conn, schema, app.username, app.password)
    config = Config()
    config.set_main_option("script_location", script_location)
    config.attributes["schema"] = schema
    config.attributes["engine"] = engine
    command.upgrade(config, "head")
    engine.dispose()


if __name__ == "__main__":
    migrate(sys.argv[1], sys.argv[2], os.environ["ADMIN_DATABASE_URL"], os.environ["DATABASE_URL"])
    print(f"{sys.argv[1]}: migrations are up to date")
