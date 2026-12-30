import secrets
from time import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app import security
from app.db import RefreshSession, Role, User, session
from app.schemas import Credentials, Profile, Refresh, Signup, Tokens, Verification

router = APIRouter(prefix="/auth", tags=["Authentication"])
DB = Annotated[AsyncSession, Depends(session)]


async def current_user(
    db: DB, credentials: Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]
):
    claims = security.decode(credentials.credentials, "access")
    user = await db.get(User, claims["sub"])
    if not user or not user.is_verified:
        raise security.invalid_token()
    return user


Current = Annotated[User, Depends(current_user)]


def require_admin(user: Current):
    if user.role != Role.ADMIN:
        raise HTTPException(403, "Administrator access required")


@router.post(
    "/signup",
    status_code=201,
    summary="Register a user",
    description="Create an unverified account. A one-time email verification code is printed to the API console.",
)
async def signup(body: Signup, db: DB) -> Profile:
    code = secrets.token_urlsafe(32)
    encoded = await run_in_threadpool(
        security.hasher.hash, body.password.get_secret_value()
    )
    user = User(
        email=body.email.lower(),
        password_hash=encoded,
        first_name=body.first_name,
        last_name=body.last_name,
        verification_hash=security.digest(code),
        created_at=int(time()),
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Email already registered") from None
    # Demo delivery only. In production enqueue email through a transactional outbox and never log codes.
    print(f"Verification code for {user.id}: {code}", flush=True)
    return Profile.model_validate(user)


@router.post(
    "/verify",
    summary="Verify an email address",
    description="Consume a single-use code within 48 hours of registration.",
)
async def verify(body: Verification, db: DB) -> Profile:
    stmt = (
        update(User)
        .where(
            User.verification_hash == security.digest(body.code.get_secret_value()),
            User.is_verified.is_(False),
            User.created_at > int(time()) - security.VERIFY_SECONDS,
        )
        .values(is_verified=True, verification_hash=None)
        .returning(User)
    )
    user = await db.scalar(stmt)
    if not user:
        raise HTTPException(400, "Invalid or expired verification code")
    await db.commit()
    return Profile.model_validate(user)


@router.post(
    "/login",
    summary="Sign in",
    description="Exchange verified account credentials for an access token and a refresh token.",
)
async def login(body: Credentials, db: DB) -> Tokens:
    user = await db.scalar(select(User).where(User.email == body.email.lower()))
    valid = await run_in_threadpool(
        security.matches,
        user.password_hash if user else security.dummy,
        body.password.get_secret_value(),
    )
    if not valid or not user:
        raise HTTPException(401, "Invalid email or password")
    if not user.is_verified:
        raise HTTPException(403, "Email verification required")
    return await security.issue(db, user.id)


@router.post(
    "/refresh",
    summary="Rotate a refresh token",
    description="Consume a valid refresh token and issue a new pair. Each refresh token works once.",
)
async def refresh(body: Refresh, db: DB) -> Tokens:
    claims = security.decode(body.refresh_token.get_secret_value(), "refresh")
    consumed = await db.scalar(
        delete(RefreshSession)
        .where(
            RefreshSession.jti == claims["jti"],
            RefreshSession.user_id == claims["sub"],
            RefreshSession.expires_at > int(time()),
        )
        .returning(RefreshSession.user_id)
    )
    if not consumed:
        raise security.invalid_token()
    return await security.issue(db, consumed)
