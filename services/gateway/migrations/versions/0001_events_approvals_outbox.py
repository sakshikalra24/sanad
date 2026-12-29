"""Audit events, approvals and the email outbox"""

from alembic import op
from sanad_common.alembic_env import isolate_tenants

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE events (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL,
            trace_id uuid NOT NULL,
            agent text NOT NULL,
            kind text NOT NULL
                CHECK (kind IN ('model_call', 'embedding', 'scan', 'tool_call', 'approval')),
            name text NOT NULL,
            decision text NOT NULL
                CHECK (decision IN ('allowed', 'blocked', 'flagged', 'pending', 'failed')),
            reason text,
            model text,
            input_tokens integer NOT NULL DEFAULT 0,
            output_tokens integer NOT NULL DEFAULT 0,
            cost_usd numeric(12, 6) NOT NULL DEFAULT 0,
            latency_ms integer,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp()
        )""")
    op.execute("CREATE INDEX events_recent ON events (tenant_id, created_at DESC)")
    op.execute("CREATE INDEX events_trace ON events (tenant_id, trace_id, created_at)")
    # Serves the budget check that runs before every model call.
    op.execute("""
        CREATE INDEX events_spend ON events (tenant_id, agent, created_at)
        INCLUDE (cost_usd) WHERE cost_usd > 0""")
    op.execute("""
        CREATE TABLE approvals (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL,
            trace_id uuid NOT NULL,
            agent text NOT NULL,
            tool text NOT NULL,
            arguments jsonb NOT NULL,
            warning text,
            status text NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'approved', 'rejected')),
            decided_by text,
            decided_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            -- A redelivered queue message must not raise the same request twice.
            UNIQUE (tenant_id, trace_id, tool, arguments)
        )""")
    op.execute("""
        CREATE TABLE outbox (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL,
            approval_id uuid NOT NULL UNIQUE REFERENCES approvals (id),
            recipient text NOT NULL,
            subject text NOT NULL,
            body text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )""")
    for table in ("events", "approvals", "outbox"):
        isolate_tenants(op, table)


def downgrade() -> None:
    for table in ("outbox", "approvals", "events"):
        op.execute(f"DROP TABLE {table}")
