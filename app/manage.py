import argparse
import asyncio

from app.bootstrap import Container
from app.config import Settings
from app.domain.users import NotFound


async def promote(email: str):
    container = Container(Settings())
    try:
        await container.profiles.promote(email)
    except NotFound as exc:
        raise SystemExit(str(exc)) from None
    finally:
        await container.engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Grant administrator privileges to a verified account"
    )
    parser.add_argument("email")
    asyncio.run(promote(parser.parse_args().email))
