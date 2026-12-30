from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.dependencies import Current, ProfileService
from app.api.schemas import Patch, Profile

router = APIRouter(tags=["Users"])


@router.get(
    "/me",
    response_model=Profile,
    summary="Read my profile",
    description="Show the current user's profile and email verification status.",
)
async def me(actor: Current):
    return actor


@router.get(
    "/users",
    response_model=list[Profile],
    summary="List users",
    description="Verified administrators can page through all registered accounts in creation order.",
)
async def users(
    actor: Current,
    service: ProfileService,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
):
    return await service.list(actor, offset, limit)


@router.get(
    "/users/{id}",
    response_model=Profile,
    summary="Find a user",
    description="Verified administrators can look up any account by UUID.",
)
async def find(id: UUID, actor: Current, service: ProfileService):
    return await service.get(actor, id)


@router.patch(
    "/users/{id}",
    response_model=Profile,
    summary="Edit profile names",
    description="Verified users can edit their own names. Verified administrators can edit any profile. Send null to clear a name.",
)
async def edit(id: UUID, body: Patch, actor: Current, service: ProfileService):
    return await service.edit(actor, id, body.model_dump(exclude_unset=True))


@router.delete(
    "/users/{id}",
    status_code=204,
    summary="Delete an account",
    description="Verified administrators can permanently delete an account, its refresh sessions and pending email.",
)
async def remove(id: UUID, actor: Current, service: ProfileService):
    await service.delete(actor, id)
