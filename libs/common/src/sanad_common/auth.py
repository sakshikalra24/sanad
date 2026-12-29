"""Verifies user tokens. Only the identity service holds the private key that signs them."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request

from .settings import common_settings

COOKIE = "sanad_session"
ISSUER = "sanad-identity"
AUDIENCE = "sanad"


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    tenant_id: UUID
    email: str
    role: str


def decode(token: str) -> Principal:
    claims = jwt.decode(
        token,
        common_settings().jwt_public_key,
        algorithms=["RS256"],
        issuer=ISSUER,
        audience=AUDIENCE,
        options={"require": ["exp", "sub", "tenant", "role", "email"]},
    )
    return Principal(UUID(claims["sub"]), UUID(claims["tenant"]), claims["email"], claims["role"])


def current_user(request: Request) -> Principal:
    header = request.headers.get("authorization", "")
    token = header[7:] if header.lower().startswith("bearer ") else request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Sign in to continue.")
    try:
        return decode(token)
    except (jwt.PyJWTError, ValueError) as exc:
        raise HTTPException(401, "Your session has expired. Sign in again.") from exc


CurrentUser = Annotated[Principal, Depends(current_user)]


def require_role(*roles: str) -> Callable[[Principal], Principal]:
    def check(user: CurrentUser) -> Principal:
        if user.role not in roles:
            raise HTTPException(403, f"This needs one of these roles: {', '.join(roles)}.")
        return user

    return check
