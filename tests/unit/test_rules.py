from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from app.application.auth import Auth
from app.application.jobs import Jobs
from app.application.ports import DeliveryError, Message
from app.application.profiles import Profiles
from app.domain.users import Forbidden, InvalidVerification, Role, TooSoon, User

NOW = datetime(2026, 1, 1, tzinfo=UTC)
USER = User(uuid4(), "person@example.org", "hash", NOW)


def test_code_attempts_expiry_and_resend():
    pending = USER.challenge("digest", NOW)
    with pytest.raises(TooSoon):
        pending.challenge("other", NOW + timedelta(seconds=59))
    for _ in range(5):
        pending = pending.verify(False, NOW)
    with pytest.raises(InvalidVerification):
        pending.verify(True, NOW)
    fresh = pending.challenge("new", NOW + timedelta(minutes=1))
    assert fresh.verify(True, NOW + timedelta(minutes=2)).is_verified
    with pytest.raises(InvalidVerification):
        fresh.verify(True, NOW + timedelta(days=1, minutes=1))
    with pytest.raises(InvalidVerification):
        pending.challenge("new", NOW + timedelta(days=2))


async def test_permissions_without_http_or_database():
    factory = Mock()
    profiles = Profiles(factory)
    with pytest.raises(Forbidden):
        await profiles.get(USER, USER.id)
    with pytest.raises(Forbidden):
        await profiles.delete(replace(USER, role=Role.ADMIN), USER.id)
    with pytest.raises(Forbidden):
        await profiles.edit(
            replace(USER, is_verified=True), uuid4(), {"last_name": "Other"}
        )
    factory.assert_not_called()


async def test_signup_uses_one_transaction_and_queues_delivery():
    transaction = AsyncMock()
    uow = transaction.__aenter__.return_value
    factory = Mock(return_value=transaction)
    passwords = AsyncMock()
    passwords.hash.return_value = "encoded"
    codes = Mock()
    codes.generate.return_value = "123456"
    codes.digest.return_value = "digest"
    provider = Mock()
    provider.issue.return_value = ("pair", "claims")
    service = Auth(factory, passwords, codes, provider, lambda: NOW)
    assert await service.signup("A@example.org", "example") == "pair"
    factory.assert_called_once()
    user = uow.users.add.await_args.args[0]
    assert user.email == "a@example.org" and user.password_hash == "encoded"
    assert not user.is_verified and user.code_digest == "digest"
    assert uow.outbox.queue.await_args.args[0].code == "123456"
    uow.sessions.add.assert_awaited_once_with("claims")
    transaction.__aexit__.assert_awaited_once_with(None, None, None)


async def test_delivery_retry():
    transaction = AsyncMock()
    outbox = transaction.__aenter__.return_value.outbox
    outbox.next_due.return_value = Message(
        USER.id, USER.email, "123456", NOW + timedelta(hours=1)
    )
    sender = AsyncMock()
    sender.send.side_effect = DeliveryError()
    jobs = Jobs(lambda: transaction, lambda: NOW, sender)
    assert await jobs.deliver(1) == 0
    outbox.retry.assert_awaited_once_with(USER.id, NOW + timedelta(seconds=10))
    outbox.discard.assert_not_called()
