import asyncio
import os
from dataclasses import replace
from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import make_url

from app.bootstrap import utcnow
from app.config import Settings
from app.domain.users import NotFound
from app.infrastructure.repositories import OutboxRepository, SessionRepository
from app.main import create_app


@pytest.fixture
async def stack():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests")
    assert make_url(url).database == "coffee_test", (
        "Use a dedicated disposable test database"
    )
    settings = Settings(
        _env_file=None,
        database_url=url,
        jwt_secret="test-only-disposable-fixture-secret",
        environment="development",
        notifier="console",
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        container = app.state.container
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            yield client, container


def credentials():
    return {"email": f"{uuid4()}@example.org", "password": "SamplePassword123"}


def bearer(token):
    return {"Authorization": "Bearer " + token}


async def register(stack, verify=True):
    client, c = stack
    body = credentials()
    response = await client.post("/auth/signup", json=body)
    assert response.status_code == 201, response.text
    pair = response.json()
    headers = bearer(pair["access_token"])
    profile = (await client.get("/me", headers=headers)).json()
    assert not profile["is_verified"] and "password_hash" not in profile
    sender = AsyncMock()
    await replace(c.jobs, notifier=sender).deliver(100)
    code = next(
        call.args[0].code
        for call in sender.send.await_args_list
        if call.args[0].email == body["email"]
    )
    if verify:
        assert (
            await client.post("/auth/verify", json={"code": code}, headers=headers)
        ).status_code == 204
    return body, pair, headers, "/users/" + profile["id"], code


async def test_signup_and_verification(stack):
    client, c = stack
    body, _, h, path, code = await register(stack, False)
    assert (
        await client.post("/auth/signup", json=dict(body, email=body["email"].upper()))
    ).status_code == 409
    assert (
        await client.post("/auth/resend-verification", headers=h)
    ).status_code == 429
    assert (
        await client.patch(path, headers=h, json={"last_name": "A"})
    ).status_code == 403
    assert (
        await client.post("/auth/verify", headers=h, json={"code": code})
    ).status_code == 204
    assert (
        await client.post("/auth/verify", headers=h, json={"code": code})
    ).status_code == 400
    assert (await client.post("/auth/login", json=body)).status_code == 200
    assert (
        await client.post("/auth/login", json=dict(body, password="invalid-pass"))
    ).status_code == 401


async def test_failed_attempts_are_committed(stack):
    client, c = stack
    _, _, h, _, code = await register(stack, False)
    wrong = "000000" if code != "000000" else "000001"
    for value in [wrong] * 5 + [code]:
        assert (
            await client.post("/auth/verify", headers=h, json={"code": value})
        ).status_code == 400


async def test_roles_and_deletion(stack):
    client, c = stack
    _, pair, h, path, _ = await register(stack)
    admin, _, a, other, _ = await register(stack)
    await c.profiles.promote(admin["email"])
    assert (await client.get("/users", headers=h)).status_code == 403
    assert (await client.get(path, headers=h)).status_code == 403
    assert (await client.delete(path, headers=h)).status_code == 403
    assert (
        await client.patch(other, headers=h, json={"first_name": "No"})
    ).status_code == 403
    assert (
        await client.patch(path, headers=h, json={"role": "admin"})
    ).status_code == 422
    assert (
        await client.patch(path, headers=h, json={"first_name": "Nora"})
    ).status_code == 200
    assert (await client.patch(path, headers=a, json={"last_name": "Test"})).json()[
        "first_name"
    ] == "Nora"
    assert len((await client.get("/users?limit=1", headers=a)).json()) == 1
    assert (await client.get(path, headers=a)).status_code == 200
    assert (await client.delete(path, headers=a)).status_code == 204
    assert (await client.get(path, headers=a)).status_code == 404
    assert (await client.get("/me", headers=h)).status_code == 401
    assert (
        await client.post(
            "/auth/refresh", json={"refresh_token": pair["refresh_token"]}
        )
    ).status_code == 401


async def test_token_separation_and_concurrent_rotation(stack):
    client, _ = stack
    _, pair, _, _, _ = await register(stack)
    assert (
        await client.get("/me", headers=bearer(pair["refresh_token"]))
    ).status_code == 401

    async def rotate(token):
        return await client.post("/auth/refresh", json={"refresh_token": token})

    assert (await rotate(pair["access_token"])).status_code == 401
    results = await asyncio.gather(*(rotate(pair["refresh_token"]) for _ in range(2)))
    assert sorted(r.status_code for r in results) == [200, 401]


async def test_atomic_registration(stack, monkeypatch):
    client, c = stack
    body = credentials()
    monkeypatch.setattr(
        OutboxRepository, "queue", AsyncMock(side_effect=RuntimeError("queue failure"))
    )
    with pytest.raises(RuntimeError, match="queue failure"):
        await client.post("/auth/signup", json=body)
    async with c.factory() as uow:
        assert await uow.users.by_email(body["email"]) is None


async def test_failed_rotation_preserves_session(stack, monkeypatch):
    _, c = stack
    _, pair, _, _, _ = await register(stack)
    with monkeypatch.context() as patch:
        patch.setattr(
            SessionRepository,
            "add",
            AsyncMock(side_effect=RuntimeError("write failure")),
        )
        with pytest.raises(RuntimeError, match="write failure"):
            await c.auth.refresh(pair["refresh_token"])
    assert await c.auth.refresh(pair["refresh_token"])


async def test_cleanup(stack):
    _, c = stack
    _, _, _, pending, _ = await register(stack, False)
    _, _, _, verified, _ = await register(stack)
    cutoff = utcnow() + timedelta(days=2)
    await replace(c.jobs, clock=lambda: cutoff).cleanup()
    async with c.factory() as uow:
        assert (await uow.users.get(UUID(verified.split("/")[-1]))).is_verified
        with pytest.raises(NotFound):
            await uow.users.get(UUID(pending.split("/")[-1]))


async def test_docs(stack):
    client, _ = stack
    paths = (await client.get("/openapi.json")).json()["paths"]
    assert "/me" in paths
    assert all(
        op["summary"] and op["description"]
        for path in paths.values()
        for op in path.values()
    )
    assert (await client.get("/me")).status_code == 401


async def test_duplicate_signup_is_safe_under_concurrency(stack):
    client, c = stack
    data = credentials()
    results = await asyncio.gather(
        *(client.post("/auth/signup", json=data) for _ in range(2))
    )
    assert sorted(r.status_code for r in results) == [201, 409]
    sender = AsyncMock()
    await replace(c.jobs, notifier=sender).deliver(100)
    assert (
        sum(call.args[0].email == data["email"] for call in sender.send.await_args_list)
        == 1
    )


async def test_resend_after_cooldown(stack):
    _, c = stack
    _, pair, _, _, _ = await register(stack, False)
    actor = await c.auth.authenticate(pair["access_token"])
    later = utcnow() + timedelta(minutes=2)
    auth = replace(c.auth, clock=lambda: later)
    await auth.resend(actor)
    sender = AsyncMock()
    await replace(c.jobs, clock=lambda: later, notifier=sender).deliver(100)
    code = next(
        call.args[0].code
        for call in sender.send.await_args_list
        if call.args[0].email == actor.email
    )
    await auth.verify(actor, code)
    assert (await auth.authenticate(pair["access_token"])).is_verified


async def test_expired_token_and_input_redaction(stack):
    client, c = stack
    pair, _ = c.tokens.issue(uuid4(), utcnow() - timedelta(days=9))
    assert (
        await client.get("/me", headers=bearer(pair.access_token))
    ).status_code == 401
    body = credentials()
    response = await client.post("/auth/signup", json=dict(body, role="admin"))
    assert response.status_code == 422 and body["password"] not in response.text
