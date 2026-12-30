import base64
import hmac
from datetime import UTC, datetime
from functools import cached_property, partial

from cryptography.fernet import Fernet
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.application.auth import Auth
from app.application.jobs import Jobs
from app.application.profiles import Profiles
from app.config import Settings
from app.infrastructure.notifications import ConsoleNotifier, SmtpNotifier
from app.infrastructure.security import ArgonPasswords, JwtProvider, VerificationCodes
from app.infrastructure.uow import SqlUnitOfWork


def utcnow():
    return datetime.now(UTC)


class Container:
    def __init__(self, settings: Settings):
        self.engine = create_async_engine(
            settings.database_url, pool_pre_ping=True, hide_parameters=True
        )
        secret = settings.jwt_secret.get_secret_value().encode()
        self.codes = VerificationCodes(hmac.digest(secret, b"verification", "sha256"))
        self.tokens = JwtProvider(hmac.digest(secret, b"jwt", "sha256"))
        cipher = Fernet(
            base64.urlsafe_b64encode(hmac.digest(secret, b"outbox", "sha256"))
        )
        self.factory = partial(
            SqlUnitOfWork,
            async_sessionmaker(self.engine, expire_on_commit=False),
            cipher,
        )
        notifier = (
            ConsoleNotifier()
            if settings.notifier == "console"
            else SmtpNotifier(
                settings.smtp_host,
                settings.smtp_port,
                settings.smtp_sender,
                settings.smtp_username,
                settings.smtp_password.get_secret_value(),
            )
        )
        self.jobs = Jobs(self.factory, utcnow, notifier)
        self.profiles = Profiles(self.factory)

    @cached_property
    def auth(self):
        return Auth(self.factory, ArgonPasswords(), self.codes, self.tokens, utcnow)
