from datetime import UTC, datetime
from unittest.mock import patch
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.application.ports import DeliveryError, Message
from app.config import Settings
from app.infrastructure.notifications import SmtpNotifier


def test_console_is_disabled_in_production():
    with pytest.raises(ValidationError, match="Production requires SMTP"):
        Settings(
            _env_file=None,
            environment="production",
            notifier="console",
            database_url="test",
            jwt_secret="x" * 32,
        )


async def test_smtp_delivery_and_failure():
    adapter = SmtpNotifier(
        "smtp.example.org", 465, "sender@example.org", "sender", "test"
    )
    message = Message(uuid4(), "user@example.org", "123456", datetime.now(UTC))
    with patch("app.infrastructure.notifications.smtplib.SMTP_SSL") as smtp:
        await adapter.send(message)
        client = smtp.return_value.__enter__.return_value
        client.login.assert_called_once_with("sender", "test")
        mail = client.send_message.call_args.args[0]
        assert mail["To"] == message.email and message.code in mail.get_content()
        client.send_message.side_effect = TimeoutError()
        with pytest.raises(DeliveryError):
            await adapter.send(message)
