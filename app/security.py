from hashlib import sha256
from time import time
from uuid import uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import RefreshSession, settings
from app.schemas import Tokens

VERIFY_SECONDS = 48 * 3600
hasher = PasswordHasher()
dummy = hasher.hash(str(uuid4()))


def matches(encoded: str, password: str):
    try:
        return hasher.verify(encoded, password)
    except VerifyMismatchError:
        return False


def digest(code: str):
    return sha256(code.encode()).hexdigest()


def invalid_token():
    return HTTPException(
        401, "Invalid or expired token", headers={"WWW-Authenticate": "Bearer"}
    )


def decode(token: str, kind: str):
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=["HS256"],
            audience="coffee-api",
            issuer="coffee-auth",
            options={"require": ["exp", "iat", "sub", "jti", "kind"]},
        )
    except jwt.InvalidTokenError:
        raise invalid_token() from None
    if claims["kind"] != kind:
        raise invalid_token()
    return claims


async def issue(db: AsyncSession, user_id: str):
    now = int(time())

    def encode(kind, ttl):
        claims = {
            "iss": "coffee-auth",
            "aud": "coffee-api",
            "sub": user_id,
            "kind": kind,
            "jti": str(uuid4()),
            "iat": now,
            "exp": now + ttl,
        }
        if kind == "refresh":
            db.add(
                RefreshSession(
                    jti=claims["jti"], user_id=user_id, expires_at=claims["exp"]
                )
            )
        return jwt.encode(
            claims, settings.jwt_secret.get_secret_value(), algorithm="HS256"
        )

    pair = Tokens(
        access_token=encode("access", 900), refresh_token=encode("refresh", 7 * 86400)
    )
    await db.commit()
    return pair
