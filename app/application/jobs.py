from dataclasses import dataclass
from datetime import timedelta

from app.application.ports import Clock, DeliveryError, Factory, Notifier
from app.domain.users import PENDING_LIFETIME


@dataclass(frozen=True)
class Jobs:
    factory: Factory
    clock: Clock
    notifier: Notifier

    async def cleanup(self) -> int:
        now = self.clock()
        async with self.factory() as uow:
            await uow.sessions.expire(now)
            return await uow.users.delete_pending(now - PENDING_LIFETIME)

    async def deliver(self, limit: int = 20) -> int:
        sent = 0
        for _ in range(limit):
            async with self.factory() as uow:
                now = self.clock()
                message = await uow.outbox.next_due(now)
                if message is None:
                    break
                if message.expires_at <= now:
                    await uow.outbox.discard(message.user_id)
                    continue
                try:
                    await self.notifier.send(message)
                except DeliveryError:
                    delay = min(3600, 10 * 2 ** min(message.failures, 9))
                    await uow.outbox.retry(
                        message.user_id, now + timedelta(seconds=delay)
                    )
                else:
                    await uow.outbox.discard(message.user_id)
                    sent += 1
        return sent
