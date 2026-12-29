from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID, uuid4

import jwt
from fastapi import APIRouter, Depends, HTTPException, Response
from pwdlib import PasswordHash
from pydantic import BaseModel, EmailStr, Field
from pydantic_settings import BaseSettings
from sanad_common import auth
from sanad_common.db import session
from sanad_common.web import create_app
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

SESSION = timedelta(hours=8)
hasher = PasswordHash.recommended()
# Compared against when an email is unknown, so both failures take the same time.
UNKNOWN_USER_HASH = hasher.hash("no such user")


class Settings(BaseSettings):
    jwt_private_key: str
    cookie_secure: bool = True


@lru_cache
def settings() -> Settings:
    return Settings()


Password = Annotated[str, Field(min_length=10, max_length=128)]
Role = Literal["owner", "approver", "viewer"]


class Register(BaseModel):
    company: Annotated[str, Field(min_length=2, max_length=120)]
    email: EmailStr
    password: Password


class Login(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(max_length=128)]


class NewUser(BaseModel):
    email: EmailStr
    password: Password
    role: Role


class User(BaseModel):
    id: UUID
    email: str
    role: Role
    company: str


app = create_app("Sanad identity")
router = APIRouter(prefix="/api/identity")

FIND = "SELECT u.*, t.name AS company FROM users u JOIN tenants t ON t.id = u.tenant_id WHERE "
ADD = "INSERT INTO users (id, tenant_id, email, password_hash, role) VALUES (:id, :t, :e, :p, :r)"


def start_session(response: Response, row) -> User:
    token = jwt.encode(
        {
            "sub": str(row.id),
            "tenant": str(row.tenant_id),
            "email": row.email,
            "role": row.role,
            "iss": auth.ISSUER,
            "aud": auth.AUDIENCE,
            "exp": datetime.now(UTC) + SESSION,
        },
        settings().jwt_private_key,
        algorithm="RS256",
    )
    response.set_cookie(
        auth.COOKIE,
        token,
        max_age=int(SESSION.total_seconds()),
        httponly=True,
        secure=settings().cookie_secure,
        samesite="strict",
    )
    return User(id=row.id, email=row.email, role=row.role, company=row.company)


def add_user(s, tenant_id: UUID, email: str, password: str, role: str) -> UUID:
    user_id = uuid4()
    params = {"id": user_id, "t": tenant_id, "e": email, "p": hasher.hash(password), "r": role}
    s.execute(text(ADD), params)
    return user_id


@router.post("/register", status_code=201)
def register(body: Register, response: Response) -> User:
    tenant_id = uuid4()
    try:
        with session() as s:
            s.execute(
                text("INSERT INTO tenants (id, name) VALUES (:id, :n)"),
                {"id": tenant_id, "n": body.company},
            )
            user_id = add_user(s, tenant_id, body.email, body.password, "owner")
            row = s.execute(text(FIND + "u.id = :id"), {"id": user_id}).one()
    except IntegrityError as exc:
        raise HTTPException(409, "That email already has an account. Sign in instead.") from exc
    return start_session(response, row)


@router.post("/login")
def login(body: Login, response: Response) -> User:
    with session() as s:
        row = s.execute(text(FIND + "lower(u.email) = lower(:e)"), {"e": body.email}).one_or_none()
    valid = hasher.verify(body.password, row.password_hash if row else UNKNOWN_USER_HASH)
    if not (row and valid):
        raise HTTPException(401, "The email or password is incorrect.")
    return start_session(response, row)


@router.post("/logout", status_code=204)
def logout(response: Response) -> None:
    response.delete_cookie(auth.COOKIE)


@router.get("/me")
def me(user: auth.CurrentUser) -> User:
    with session() as s:
        row = s.execute(text(FIND + "u.id = :id"), {"id": user.user_id}).one_or_none()
    if row is None:
        raise HTTPException(401, "This account no longer exists.")
    return User(id=row.id, email=row.email, role=row.role, company=row.company)


Owner = Annotated[auth.Principal, Depends(auth.require_role("owner"))]


@router.get("/users")
def list_users(user: Owner) -> list[User]:
    with session() as s:
        rows = s.execute(
            text(FIND + "u.tenant_id = :t ORDER BY u.created_at"), {"t": user.tenant_id}
        ).all()
    return [User(id=r.id, email=r.email, role=r.role, company=r.company) for r in rows]


@router.post("/users", status_code=201)
def create_user(body: NewUser, user: Owner) -> User:
    try:
        with session() as s:
            user_id = add_user(s, user.tenant_id, body.email, body.password, body.role)
            row = s.execute(text(FIND + "u.id = :id"), {"id": user_id}).one()
    except IntegrityError as exc:
        raise HTTPException(409, "That email already has an account.") from exc
    return User(id=row.id, email=row.email, role=row.role, company=row.company)


app.include_router(router)
