import asyncio
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.application.ports import Claims, Tokens
from app.domain.users import Unauthorized


class ArgonPasswords:
    def __init__(self):
        self.hasher = PasswordHasher()
        self.dummy = self.hasher.hash(secrets.token_hex(32))
        self.slots = asyncio.Semaphore(4)

    async def hash(self, password):
        async with self.slots:
            return await asyncio.to_thread(self.hasher.hash, password)

    async def matches(self, password, encoded):
        async with self.slots:
            try:
                return await asyncio.to_thread(
                    self.hasher.verify, encoded or self.dummy, password
                )
            except VerifyMismatchError:
                return False


class VerificationCodes:
    def __init__(self, key: bytes):
        self.key = key

    def generate(self):
        return f"{secrets.randbelow(1000000):06d}"

    def digest(self, uid, code):
        return hmac.digest(self.key, f"{uid}:{code}".encode(), "sha256").hex()

    def matches(self, uid, code, digest):
        return hmac.compare_digest(self.digest(uid, code), digest or "")


class JwtProvider:
    def __init__(self, key: bytes):
        self.key = key

    def issue(self, uid, now):
        def encode(kind, ttl):
            claims = Claims(uid, uuid4(), now + ttl)
            token = jwt.encode(
                {
                    "iss": "coffee-auth",
                    "aud": "coffee-api",
                    "type": kind,
                    "sub": str(uid),
                    "jti": str(claims.jti),
                    "exp": claims.expires_at,
                    "iat": now,
                },
                self.key,
                algorithm="HS256",
            )
            return token, claims

        access, _ = encode("access", timedelta(minutes=15))
        refresh, claims = encode("refresh", timedelta(days=7))
        return Tokens(access, refresh), claims

    def read(self, token, kind):
        try:
            data = jwt.decode(
                token,
                self.key,
                algorithms=["HS256"],
                issuer="coffee-auth",
                audience="coffee-api",
                options={"require": ["exp", "iat", "type", "sub", "jti"]},
            )
            if data["type"] != kind:
                raise Unauthorized("Wrong token type")
            return Claims(
                UUID(data["sub"]),
                UUID(data["jti"]),
                datetime.fromtimestamp(data["exp"], UTC),
            )
        except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError):
            raise Unauthorized("Invalid or expired token") from None
