from cryptography.fernet import Fernet
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.infrastructure.repositories import (
    OutboxRepository,
    SessionRepository,
    UserRepository,
)


class SqlUnitOfWork:
    """One fresh session and one atomic transaction per application operation."""

    def __init__(self, sessions: async_sessionmaker, cipher: Fernet):
        self.transaction = sessions.begin()
        self.cipher = cipher

    async def __aenter__(self):
        db = await self.transaction.__aenter__()
        self.users = UserRepository(db)
        self.sessions = SessionRepository(db)
        self.outbox = OutboxRepository(db, self.cipher)
        return self

    async def __aexit__(self, exc_type, exc, tb):
        # SQLAlchemy commits only on normal exit, otherwise rolls back and closes.
        await self.transaction.__aexit__(exc_type, exc, tb)
