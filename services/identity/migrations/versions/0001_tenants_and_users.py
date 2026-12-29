"""Tenants and users"""

from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE tenants (
            id uuid PRIMARY KEY,
            name text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )""")
    # Sign-in looks users up by email before the tenant is known, so this table has no
    # row-level policy. Only the identity service's role can read it.
    op.execute("""
        CREATE TABLE users (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants (id),
            email text NOT NULL,
            password_hash text NOT NULL,
            role text NOT NULL CHECK (role IN ('owner', 'approver', 'viewer')),
            created_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute("CREATE UNIQUE INDEX users_email ON users (lower(email))")
    op.execute("CREATE INDEX users_tenant ON users (tenant_id)")


def downgrade() -> None:
    op.execute("DROP TABLE users")
    op.execute("DROP TABLE tenants")
