"""Database access with tenant isolation enforced by Postgres row-level security.

Every tenant-owned table has a policy comparing `tenant_id` with the `app.tenant_id` setting.
`tenant_session` sets it for one transaction, so a query that forgets its WHERE clause returns
nothing from other tenants instead of leaking their rows.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from uuid import UUID

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from .settings import common_settings


@lru_cache
def engine() -> Engine:
    return create_engine(
        common_settings().database_url, pool_pre_ping=True, pool_size=5, max_overflow=5
    )


@contextmanager
def session() -> Iterator[Session]:
    """A transaction with no tenant set: tenant-owned tables look empty."""
    with Session(engine(), expire_on_commit=False) as s, s.begin():
        yield s


@contextmanager
def tenant_session(tenant_id: UUID) -> Iterator[Session]:
    with session() as s:
        s.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)})
        yield s
