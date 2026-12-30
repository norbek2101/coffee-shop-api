from dataclasses import dataclass
from uuid import UUID, uuid4

from app.application.ports import (
    Clock,
    Codes,
    Factory,
    Message,
    Passwords,
    TokenProvider,
    Tokens,
    UnitOfWork,
)
from app.domain.users import (
    CODE_LIFETIME,
    InvalidVerification,
    NotFound,
    Unauthorized,
    User,
)


@dataclass(frozen=True)
class Auth:
    factory: Factory
    passwords: Passwords
    codes: Codes
    tokens: TokenProvider
    clock: Clock

    async def _issue(self, uow: UnitOfWork, user: User) -> Tokens:
        pair, claims = self.tokens.issue(user.id, self.clock())
        await uow.sessions.add(claims)
        return pair

    async def _challenge(self, uow: UnitOfWork, user: User, *, new: bool) -> None:
        now = self.clock()
        code = self.codes.generate()
        pending = user.challenge(self.codes.digest(user.id, code), now)
        if new:
            await uow.users.add(pending)
        else:
            await uow.users.save(pending)
        await uow.outbox.queue(
            Message(user.id, user.email, code, min(user.deadline, now + CODE_LIFETIME))
        )

    async def signup(
        self,
        email: str,
        password: str,
        first_name: str | None = None,
        last_name: str | None = None,
    ) -> Tokens:
        hashed = await self.passwords.hash(password)
        user = User(uuid4(), email.lower(), hashed, self.clock(), first_name, last_name)
        async with self.factory() as uow:
            await self._challenge(uow, user, new=True)
            return await self._issue(uow, user)

    async def login(self, email: str, password: str) -> Tokens:
        async with self.factory() as uow:
            user = await uow.users.by_email(email.lower())
        valid = await self.passwords.matches(
            password, user.password_hash if user else None
        )
        if not valid or not user:
            raise Unauthorized("Invalid credentials")
        async with self.factory() as uow:
            current = await self._active(uow, user.id, lock=True)
            return await self._issue(uow, current)

    async def _active(self, uow: UnitOfWork, uid: UUID, *, lock: bool = False) -> User:
        try:
            user = await uow.users.get(uid, lock=lock)
        except NotFound:
            raise Unauthorized("Invalid credentials") from None
        if not user.is_verified and self.clock() >= user.deadline:
            raise Unauthorized("Registration expired")
        return user

    async def authenticate(self, token: str) -> User:
        claims = self.tokens.read(token, "access")
        async with self.factory() as uow:
            return await self._active(uow, claims.subject)

    async def refresh(self, token: str) -> Tokens:
        claims = self.tokens.read(token, "refresh")
        async with self.factory() as uow:
            user = await self._active(uow, claims.subject, lock=True)
            if not await uow.sessions.consume(claims, self.clock()):
                raise Unauthorized("Invalid refresh token")
            return await self._issue(uow, user)

    async def resend(self, actor: User) -> None:
        async with self.factory() as uow:
            user = await uow.users.get(actor.id, lock=True)
            await self._challenge(uow, user, new=False)

    async def verify(self, actor: User, code: str) -> None:
        async with self.factory() as uow:
            user = await uow.users.get(actor.id, lock=True)
            valid = self.codes.matches(user.id, code, user.code_digest)
            updated = user.verify(valid, self.clock())
            await uow.users.save(updated)
            if updated.is_verified:
                await uow.outbox.discard(user.id)
        # Commit the failed attempt before reporting the validation error.
        if not updated.is_verified:
            raise InvalidVerification("Invalid or expired code")
