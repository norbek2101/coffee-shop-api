import asyncio
import smtplib
import ssl
from email.message import EmailMessage

from app.application.ports import DeliveryError, Message


class ConsoleNotifier:
    """Local development only. Use SMTP in production."""

    async def send(self, message: Message):
        print(f"Verification code for {message.email}: {message.code}", flush=True)


class SmtpNotifier:
    def __init__(self, host, port, sender, username, password):
        self.host, self.port, self.sender = host, port, sender
        self.username, self.password = username, password

    def _send(self, message):
        mail = EmailMessage()
        mail["From"] = self.sender
        mail["To"] = message.email
        mail["Subject"] = "Verify your Coffee Shop account"
        mail.set_content(
            f"Your code is {message.code}. It expires at {message.expires_at.isoformat()}."
        )
        with smtplib.SMTP_SSL(
            self.host, self.port, context=ssl.create_default_context(), timeout=8
        ) as client:
            client.login(self.username, self.password)
            client.send_message(mail)

    async def send(self, message):
        try:
            await asyncio.to_thread(self._send, message)
        except OSError as exc:
            raise DeliveryError("SMTP delivery failed") from exc
