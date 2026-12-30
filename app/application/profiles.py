from dataclasses import dataclass, replace
from uuid import UUID

from app.application.ports import Factory
from app.domain.users import NotFound, Role, User


@dataclass(frozen=True)
class Profiles:
    factory: Factory

    async def list(self, actor: User, offset: int, limit: int) -> list[User]:
        actor.require_admin()
        async with self.factory() as uow:
            return await uow.users.list(offset, limit)

    async def get(self, actor: User, uid: UUID) -> User:
        actor.require_admin()
        async with self.factory() as uow:
            return await uow.users.get(uid)

    async def edit(
        self, actor: User, uid: UUID, changes: dict[str, str | None]
    ) -> User:
        actor.require_edit_access(uid)
        if not changes or not changes.keys() <= {"first_name", "last_name"}:
            raise ValueError("Only profile names can be changed")
        async with self.factory() as uow:
            target = await uow.users.get(uid, lock=True)
            updated = replace(target, **changes)
            await uow.users.save(updated)
            return updated

    async def delete(self, actor: User, uid: UUID) -> None:
        actor.require_admin()
        async with self.factory() as uow:
            await uow.users.delete(uid)

    async def promote(self, email: str) -> None:
        async with self.factory() as uow:
            user = await uow.users.by_email(email.lower())
            if not user or not user.is_verified:
                raise NotFound("Verified account required")
            current = await uow.users.get(user.id, lock=True)
            await uow.users.save(replace(current, role=Role.ADMIN))
