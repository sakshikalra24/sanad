import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sanad_common import testing

PASSWORD = "correct horse battery"


@pytest.fixture(scope="module")
def app():
    testing.fresh_database("identity", str(Path(__file__).parents[1] / "migrations"))
    os.environ["JWT_PRIVATE_KEY"] = testing.PRIVATE_KEY
    os.environ["COOKIE_SECURE"] = "false"
    from sanad_identity.main import app

    return app


def signed_up(app, email: str, company: str = "Falcon Trading") -> TestClient:
    client = TestClient(app)
    body = {"company": company, "email": email, "password": PASSWORD}
    assert client.post("/api/identity/register", json=body).status_code == 201
    return client


def test_register_signs_the_owner_in(app):
    client = signed_up(app, "owner@falcon.example.com")
    me = client.get("/api/identity/me").json()
    assert (me["role"], me["company"]) == ("owner", "Falcon Trading")


def test_session_cookie_is_not_readable_by_scripts(app):
    body = {"company": "Oryx", "email": "cookie@oryx.example.com", "password": PASSWORD}
    cookie = TestClient(app).post("/api/identity/register", json=body).headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie


def test_email_is_unique_whatever_its_case(app):
    signed_up(app, "same@falcon.example.com")
    body = {"company": "Copy", "email": "SAME@falcon.example.com", "password": PASSWORD}
    assert TestClient(app).post("/api/identity/register", json=body).status_code == 409


def test_wrong_password_and_unknown_email_look_the_same(app):
    signed_up(app, "known@falcon.example.com")
    replies = [
        TestClient(app).post("/api/identity/login", json={"email": e, "password": "wrong"})
        for e in ("known@falcon.example.com", "unknown@falcon.example.com")
    ]
    assert [r.status_code for r in replies] == [401, 401]
    assert replies[0].json() == replies[1].json()


def test_viewers_cannot_manage_users(app):
    owner = signed_up(app, "boss@falcon.example.com")
    viewer = {"email": "viewer@falcon.example.com", "password": PASSWORD, "role": "viewer"}
    assert owner.post("/api/identity/users", json=viewer).status_code == 201
    client = TestClient(app)
    client.post("/api/identity/login", json={"email": viewer["email"], "password": PASSWORD})
    assert client.get("/api/identity/users").status_code == 403


def test_owners_only_see_their_own_company(app):
    signed_up(app, "a@one.example.com", "One")
    other = signed_up(app, "b@two.example.com", "Two")
    assert [u["email"] for u in other.get("/api/identity/users").json()] == ["b@two.example.com"]


def test_forged_token_is_rejected(app):
    header, payload, signature = testing.token().split(".")
    forged = {"authorization": f"Bearer {header}.{payload}.{signature[::-1]}"}
    assert TestClient(app).get("/api/identity/me", headers=forged).status_code == 401
