"""Contracts, clauses, invoices, lines and findings"""

from alembic import op
from sanad_common.alembic_env import isolate_tenants

revision = "0001"
down_revision = None

TABLES = ("contracts", "clauses", "invoices", "invoice_lines", "findings")


def upgrade() -> None:
    op.execute("""
        CREATE TABLE contracts (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL,
            title text NOT NULL,
            supplier_name text NOT NULL,
            supplier_email text NOT NULL,
            filename text NOT NULL,
            status text NOT NULL DEFAULT 'processing'
                CHECK (status IN ('processing', 'ready', 'failed')),
            error text,
            created_by text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, id)
        )""")
    # No vector index: every search is limited to one contract, so Postgres compares a few dozen
    # clauses exactly. An approximate index would cost recall and memory for no gain.
    op.execute("""
        CREATE TABLE clauses (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL,
            contract_id uuid NOT NULL,
            position integer NOT NULL,
            ref text NOT NULL,
            heading text NOT NULL,
            text text NOT NULL,
            embedding vector(512) NOT NULL,
            search tsvector GENERATED ALWAYS AS
                (to_tsvector('english', heading || ' ' || text)) STORED,
            FOREIGN KEY (tenant_id, contract_id) REFERENCES contracts (tenant_id, id)
                ON DELETE CASCADE,
            UNIQUE (contract_id, position)
        )""")
    op.execute("""
        CREATE TABLE invoices (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL,
            contract_id uuid NOT NULL,
            filename text NOT NULL,
            status text NOT NULL DEFAULT 'processing' CHECK (status IN
                ('processing', 'needs_review', 'clean', 'resolved', 'failed')),
            error text,
            number text,
            invoice_date date,
            currency text,
            subtotal numeric(14, 2),
            vat numeric(14, 2),
            total numeric(14, 2),
            at_risk numeric(14, 2) NOT NULL DEFAULT 0,
            warning text,
            created_by text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            processed_at timestamptz,
            UNIQUE (tenant_id, id),
            FOREIGN KEY (tenant_id, contract_id) REFERENCES contracts (tenant_id, id)
        )""")
    op.execute("CREATE INDEX invoices_recent ON invoices (tenant_id, created_at DESC)")
    op.execute("CREATE INDEX invoices_number ON invoices (tenant_id, contract_id, lower(number))")
    op.execute("""
        CREATE TABLE invoice_lines (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL,
            invoice_id uuid NOT NULL,
            position integer NOT NULL,
            description text NOT NULL,
            quantity numeric(14, 4) NOT NULL,
            unit_price numeric(14, 4) NOT NULL,
            amount numeric(14, 2) NOT NULL,
            agreed_rate numeric(14, 4),
            FOREIGN KEY (tenant_id, invoice_id) REFERENCES invoices (tenant_id, id)
                ON DELETE CASCADE,
            UNIQUE (invoice_id, position)
        )""")
    op.execute("""
        CREATE TABLE findings (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL,
            invoice_id uuid NOT NULL,
            line_position integer,
            kind text NOT NULL,
            title text NOT NULL,
            detail text NOT NULL,
            amount numeric(14, 2) NOT NULL,
            clause_id uuid REFERENCES clauses (id) ON DELETE SET NULL,
            quote text,
            status text NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'confirmed', 'dismissed')),
            decided_by text,
            decided_at timestamptz,
            FOREIGN KEY (tenant_id, invoice_id) REFERENCES invoices (tenant_id, id)
                ON DELETE CASCADE
        )""")
    op.execute("CREATE INDEX findings_invoice ON findings (invoice_id)")
    for table in TABLES:
        isolate_tenants(op, table)


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE {table}")
