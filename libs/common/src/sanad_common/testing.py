"""Test helpers: a throwaway database per service and signed tokens."""

import os
from uuid import UUID, uuid4

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import create_engine, make_url, text

from . import auth, db
from .migrate import migrate
from .settings import common_settings

ADMIN_URL = os.environ.get(
    "TEST_ADMIN_DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/postgres"
)
_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PRIVATE_KEY = _key.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
).decode()
PUBLIC_KEY = (
    _key.public_key()
    .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    .decode()
)


def fresh_database(schema: str, migrations: str) -> None:
    """Create an empty database, migrate it, and point the service's settings at it."""
    name = f"test_{schema}"
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        c.execute(text(f"CREATE DATABASE {name}"))
    admin.dispose()
    owner = make_url(ADMIN_URL).set(database=name)
    app = owner.set(username=f"test_{schema}_app", password="test")  # noqa: S106
    app_url = app.render_as_string(hide_password=False)
    migrate(schema, migrations, owner.render_as_string(hide_password=False), app_url)
    os.environ["DATABASE_URL"] = app_url
    os.environ["JWT_PUBLIC_KEY"] = PUBLIC_KEY
    common_settings.cache_clear()
    db.engine.cache_clear()


def token(tenant: UUID | None = None, role: str = "owner") -> str:
    return jwt.encode(
        {
            "sub": str(uuid4()),
            "tenant": str(tenant or uuid4()),
            "email": "reviewer@example.com",
            "role": role,
            "iss": auth.ISSUER,
            "aud": auth.AUDIENCE,
            "exp": 4_102_444_800,
        },
        PRIVATE_KEY,
        algorithm="RS256",
    )


def headers(tenant: UUID | None = None, role: str = "owner") -> dict[str, str]:
    return {"authorization": f"Bearer {token(tenant, role)}"}
