from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select

from app.auth import DB, Current, require_admin
from app.db import Role, User
from app.schemas import Patch, Profile

router = APIRouter(tags=["Users"])
admin = [Depends(require_admin)]


async def find(db: DB, id: UUID):
    user = await db.get(User, str(id))
    if not user:
        raise HTTPException(404, "User not found")
    return user


@router.get(
    "/me",
    summary="Get my profile",
    description="Return the profile associated with the access token.",
)
async def me(user: Current) -> Profile:
    return Profile.model_validate(user)


@router.get(
    "/users",
    dependencies=admin,
    summary="List users",
    description="Administrators can page through all accounts, including unverified users.",
)
async def users(
    db: DB,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> list[Profile]:
    rows = await db.scalars(
        select(User).order_by(User.created_at, User.id).offset(offset).limit(limit)
    )
    return [Profile.model_validate(row) for row in rows]


@router.get(
    "/users/{id}",
    dependencies=admin,
    summary="Find a user",
    description="Administrators can retrieve a profile by its unique ID.",
)
async def get_user(db: DB, id: UUID) -> Profile:
    return Profile.model_validate(await find(db, id))


@router.patch(
    "/users/{id}",
    summary="Update profile names",
    description="Edit your own first or last name. Administrators may edit any profile. Send null to clear a name.",
)
async def patch(db: DB, id: UUID, user: Current, body: Patch) -> Profile:
    if user.role != Role.ADMIN and str(id) != user.id:
        raise HTTPException(403, "Cannot edit another profile")
    target = await find(db, id)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(target, field, value)
    await db.commit()
    return Profile.model_validate(target)


@router.delete(
    "/users/{id}",
    dependencies=admin,
    status_code=204,
    summary="Delete a user",
    description="Administrators can permanently remove an account and its refresh sessions.",
)
async def remove(db: DB, id: UUID):
    await db.delete(await find(db, id))
    await db.commit()
