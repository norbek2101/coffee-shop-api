from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol, Self
from uuid import UUID

from app.domain.users import User


@dataclass(frozen=True)
class Tokens:
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    token_type: str = "bearer"


@dataclass(frozen=True)
class Claims:
    subject: UUID
    jti: UUID
    expires_at: datetime


@dataclass(frozen=True)
class Message:
    user_id: UUID
    email: str
    code: str = field(repr=False)
    expires_at: datetime
    failures: int = 0


class Users(Protocol):
    async def get(self, uid: UUID, *, lock: bool = False) -> User: ...
    async def by_email(self, email: str) -> User | None: ...
    async def list(self, offset: int, limit: int) -> list[User]: ...
    async def add(self, user: User) -> None: ...
    async def save(self, user: User) -> None: ...
    async def delete(self, uid: UUID) -> None: ...
    async def delete_pending(self, cutoff: datetime) -> int: ...


class Sessions(Protocol):
    async def add(self, claims: Claims) -> None: ...
    async def consume(self, claims: Claims, now: datetime) -> bool: ...
    async def expire(self, now: datetime) -> None: ...


class Outbox(Protocol):
    async def queue(self, message: Message) -> None: ...
    async def next_due(self, now: datetime) -> Message | None: ...
    async def discard(self, uid: UUID) -> None: ...
    async def retry(self, uid: UUID, when: datetime) -> None: ...


class UnitOfWork(Protocol):
    users: Users
    sessions: Sessions
    outbox: Outbox

    async def __aenter__(self) -> Self: ...
    async def __aexit__(self, exc_type, exc, tb) -> None: ...


Factory = Callable[[], UnitOfWork]
Clock = Callable[[], datetime]


class Passwords(Protocol):
    async def hash(self, password: str) -> str: ...
    async def matches(self, password: str, encoded: str | None) -> bool: ...


class Codes(Protocol):
    def generate(self) -> str: ...
    def digest(self, uid: UUID, code: str) -> str: ...
    def matches(self, uid: UUID, code: str, digest: str | None) -> bool: ...


class TokenProvider(Protocol):
    def issue(self, uid: UUID, now: datetime) -> tuple[Tokens, Claims]: ...
    def read(self, token: str, kind: Literal["access", "refresh"]) -> Claims: ...


class DeliveryError(Exception):
    pass


class Notifier(Protocol):
    async def send(self, message: Message) -> None: ...
