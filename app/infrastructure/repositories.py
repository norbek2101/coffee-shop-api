from dataclasses import asdict, dataclass, fields
from datetime import UTC, datetime

from cryptography.fernet import Fernet
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.ports import Message
from app.domain.users import DuplicateEmail, NotFound, Role, User
from app.infrastructure.models import MailRow, SessionRow, UserRow


def entity(row: UserRow) -> User:
    values = {f.name: getattr(row, f.name) for f in fields(User)}
    values["role"] = Role(row.role)
    return User(**values)


@dataclass
class UserRepository:
    db: AsyncSession

    async def get(self, uid, *, lock=False):
        query = select(UserRow).where(UserRow.id == uid)
        if lock:
            query = query.with_for_update()
        row = await self.db.scalar(query)
        if not row:
            raise NotFound("User not found")
        return entity(row)

    async def by_email(self, email):
        row = await self.db.scalar(select(UserRow).where(UserRow.email == email))
        return entity(row) if row else None

    async def list(self, offset, limit):
        rows = await self.db.scalars(
            select(UserRow)
            .order_by(UserRow.created_at, UserRow.id)
            .offset(offset)
            .limit(limit)
        )
        return [entity(row) for row in rows]

    async def add(self, user):
        created = await self.db.scalar(
            insert(UserRow)
            .values(**asdict(user))
            .on_conflict_do_nothing(index_elements=[UserRow.email])
            .returning(UserRow.id)
        )
        if not created:
            raise DuplicateEmail("Email already registered")

    async def save(self, user):
        values = asdict(user)
        uid = values.pop("id")
        found = await self.db.scalar(
            update(UserRow)
            .where(UserRow.id == uid)
            .values(**values)
            .returning(UserRow.id)
        )
        if not found:
            raise NotFound("User not found")

    async def delete(self, uid):
        removed = await self.db.scalar(
            delete(UserRow).where(UserRow.id == uid).returning(UserRow.id)
        )
        if not removed:
            raise NotFound("User not found")

    async def delete_pending(self, cutoff):
        result = await self.db.execute(
            delete(UserRow).where(
                UserRow.is_verified.is_(False), UserRow.created_at <= cutoff
            )
        )
        return result.rowcount


@dataclass
class SessionRepository:
    db: AsyncSession

    async def add(self, claims):
        self.db.add(
            SessionRow(
                jti=claims.jti, user_id=claims.subject, expires_at=claims.expires_at
            )
        )

    async def consume(self, claims, now):
        return (
            await self.db.scalar(
                delete(SessionRow)
                .where(
                    SessionRow.jti == claims.jti,
                    SessionRow.user_id == claims.subject,
                    SessionRow.expires_at > now,
                )
                .returning(SessionRow.jti)
            )
            is not None
        )

    async def expire(self, now):
        await self.db.execute(delete(SessionRow).where(SessionRow.expires_at <= now))


@dataclass
class OutboxRepository:
    db: AsyncSession
    cipher: Fernet

    async def queue(self, message):
        values = dict(
            email=message.email,
            encrypted_code=self.cipher.encrypt(message.code.encode()),
            expires_at=message.expires_at,
            failures=0,
            available_at=datetime.now(UTC),
        )
        await self.db.execute(
            insert(MailRow)
            .values(user_id=message.user_id, **values)
            .on_conflict_do_update(index_elements=[MailRow.user_id], set_=values)
        )

    async def next_due(self, now):
        row = await self.db.scalar(
            select(MailRow)
            .where(MailRow.available_at <= now)
            .order_by(MailRow.available_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if row:
            return Message(
                row.user_id,
                row.email,
                self.cipher.decrypt(row.encrypted_code).decode(),
                row.expires_at,
                row.failures,
            )
        return None

    async def discard(self, uid):
        await self.db.execute(delete(MailRow).where(MailRow.user_id == uid))

    async def retry(self, uid, when):
        await self.db.execute(
            update(MailRow)
            .where(MailRow.user_id == uid)
            .values(failures=MailRow.failures + 1, available_at=when)
        )
