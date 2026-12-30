import secrets
import sqlite3
import time

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

CREDS = {"email": "user@example.org", "password": "Strong sample password"}


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    path = tmp_path_factory.mktemp("db") / "test.db"
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{path}")
        mp.setenv("JWT_SECRET", secrets.token_hex(32))
        command.upgrade(Config("alembic.ini"), "head")
        from app.main import app

        with TestClient(app) as client:
            yield client, path


@pytest.fixture
def client(api):
    client, path = api
    with sqlite3.connect(path) as db:
        db.execute("delete from refresh_sessions")
        db.execute("delete from users")
    return client


def register(client, capsys, creds=CREDS):
    r = client.post("/auth/signup", json=creds)
    assert r.status_code == 201
    assert r.json()["is_verified"] is False
    assert "hash" not in r.text and "password" not in r.text
    return r.json()["id"], capsys.readouterr().out.split()[-1]


def account(client, capsys, creds=CREDS):
    uid, code = register(client, capsys, creds)
    assert client.post("/auth/verify", json={"code": code}).json()["is_verified"]
    tokens = client.post("/auth/login", json=creds).json()
    return (
        "/users/" + uid,
        {"Authorization": "Bearer " + tokens["access_token"]},
        tokens,
    )


def test_registration(client, capsys):
    _, code = register(client, capsys)
    assert (
        client.post(
            "/auth/signup", json=dict(CREDS, email="USER@example.org")
        ).status_code
        == 409
    )
    assert client.post("/auth/login", json=CREDS).status_code == 403
    assert (
        client.post(
            "/auth/login", json=dict(CREDS, password="incorrect password")
        ).status_code
        == 401
    )
    for value, status in [("bad", 400), (code, 200), (code, 400)]:
        assert client.post("/auth/verify", json={"code": value}).status_code == status


def test_rotation(client, capsys):
    _, headers, pair = account(client, capsys)
    assert client.get("/me", headers=headers).status_code == 200
    assert (
        client.get(
            "/me", headers={"Authorization": "Bearer " + pair["refresh_token"]}
        ).status_code
        == 401
    )
    for key, status in [
        ("access_token", 401),
        ("refresh_token", 200),
        ("refresh_token", 401),
    ]:
        r = client.post("/auth/refresh", json={"refresh_token": pair[key]})
        assert r.status_code == status
        if status == 200:
            assert pair["refresh_token"] != r.json()["refresh_token"]
            assert (
                client.get(
                    "/me",
                    headers={"Authorization": "Bearer " + r.json()["access_token"]},
                ).status_code
                == 200
            )


def test_permissions(client, capsys):
    url, h, _ = account(client, capsys)
    assert client.get("/me").status_code == 401
    assert client.get("/users", headers=h).status_code == 403
    assert client.get(url, headers=h).status_code == 403
    assert client.delete(url, headers=h).status_code == 403
    for body in [
        {},
        {"role": "Admin"},
        {"is_verified": True},
        {"email": "new@example.org"},
    ]:
        assert client.patch(url, json=body, headers=h).status_code == 422
    assert (
        client.patch(url, json={"first_name": "Ana"}, headers=h).json()["first_name"]
        == "Ana"
    )
    assert (
        client.patch(url, json={"last_name": "Lee"}, headers=h).json()["first_name"]
        == "Ana"
    )


def test_admin(client, capsys):
    from app.manage import promote

    url, h, pair = account(client, capsys)
    other, admin, _ = account(client, capsys, dict(CREDS, email="admin@example.org"))
    client.portal.call(promote, "admin@example.org")
    assert client.patch(other, json={"last_name": "Test"}, headers=h).status_code == 403
    assert len(client.get("/users?limit=1", headers=admin).json()) == 1
    assert client.get(url, headers=admin).json()["email"] == CREDS["email"]
    assert (
        client.patch(url, json={"last_name": "Test"}, headers=admin).status_code == 200
    )
    assert client.delete(url, headers=admin).status_code == 204
    assert client.get(url, headers=admin).status_code == 404
    assert client.get("/me", headers=h).status_code == 401
    assert (
        client.post(
            "/auth/refresh", json={"refresh_token": pair["refresh_token"]}
        ).status_code
        == 401
    )


def test_cleanup(client, api, capsys):
    from app.manage import cleanup

    account(client, capsys)
    expired, code = register(client, capsys, dict(CREDS, email="old@example.org"))
    with sqlite3.connect(api[1]) as db:
        db.execute("update users set created_at=?", (int(time.time()) - 172800,))
    register(client, capsys, dict(CREDS, email="new@example.org"))
    assert client.post("/auth/verify", json={"code": code}).status_code == 400
    client.portal.call(cleanup)
    with sqlite3.connect(api[1]) as db:
        assert db.execute("select count(*) from users").fetchone() == (2,)
        assert not db.execute("select id from users where id=?", (expired,)).fetchone()


def test_docs_and_validation(client):
    paths = client.get("/openapi.json").json()["paths"]
    operations = [op for path in paths.values() for op in path.values()]
    assert len(operations) == 9 and all(
        op["summary"] and op["description"] for op in operations
    )
    r = client.post("/auth/signup", json=dict(CREDS, password="shortpwd"))
    assert r.status_code == 422 and "shortpwd" not in r.text
