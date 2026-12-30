from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

PENDING_LIFETIME = timedelta(days=2)
CODE_LIFETIME = timedelta(hours=24)
RESEND_DELAY = timedelta(minutes=1)


class DomainError(Exception):
    pass


class DuplicateEmail(DomainError):
    pass


class Unauthorized(DomainError):
    pass


class Forbidden(DomainError):
    pass


class NotFound(DomainError):
    pass


class TooSoon(DomainError):
    pass


class InvalidVerification(DomainError):
    pass


class Role(StrEnum):
    USER = "user"
    ADMIN = "admin"


@dataclass(frozen=True, slots=True)
class User:
    id: UUID
    email: str
    password_hash: str = field(repr=False)
    created_at: datetime
    first_name: str | None = None
    last_name: str | None = None
    role: Role = Role.USER
    is_verified: bool = False
    code_digest: str | None = field(default=None, repr=False)
    sent_at: datetime | None = None
    attempts: int = 0

    def require_admin(self):
        if self.role != Role.ADMIN or not self.is_verified:
            raise Forbidden("Verified administrator required")

    def require_edit_access(self, target: UUID):
        if not self.is_verified or (self.id != target and self.role != Role.ADMIN):
            raise Forbidden("Profile update denied")

    @property
    def deadline(self):
        return self.created_at + PENDING_LIFETIME

    def challenge(self, digest: str, now: datetime):
        if self.is_verified or now >= self.deadline:
            raise InvalidVerification("Account is verified or expired")
        if self.sent_at and now < self.sent_at + RESEND_DELAY:
            raise TooSoon("Wait one minute before requesting another code")
        return replace(self, code_digest=digest, sent_at=now, attempts=0)

    def verify(self, valid: bool, now: datetime):
        if (
            self.is_verified
            or not self.sent_at
            or self.attempts >= 5
            or now >= min(self.deadline, self.sent_at + CODE_LIFETIME)
        ):
            raise InvalidVerification("Invalid or expired code")
        if not valid:
            return replace(self, attempts=self.attempts + 1)
        return replace(
            self, is_verified=True, code_digest=None, sent_at=None, attempts=0
        )
