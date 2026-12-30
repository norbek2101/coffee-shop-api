import argparse
import asyncio
from time import time

from sqlalchemy import delete, update

from app.db import RefreshSession, Role, User, engine, sessions
from app.security import VERIFY_SECONDS


async def cleanup():
    now = int(time())
    async with sessions.begin() as db:
        await db.execute(
            delete(User).where(
                User.is_verified.is_(False), User.created_at <= now - VERIFY_SECONDS
            )
        )
        await db.execute(delete(RefreshSession).where(RefreshSession.expires_at <= now))


async def promote(email):
    async with sessions.begin() as db:
        result = await db.execute(
            update(User)
            .where(User.email == email.lower(), User.is_verified.is_(True))
            .values(role=Role.ADMIN)
        )
        if not result.rowcount:
            raise SystemExit("Verified account not found")


async def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(required=True, dest="command")
    commands.add_parser("promote").add_argument("email")
    commands.add_parser("cleanup").add_argument("--loop", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "promote":
            return await promote(args.email)
        while True:
            await cleanup()
            if not args.loop:
                break
            await asyncio.sleep(300)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
