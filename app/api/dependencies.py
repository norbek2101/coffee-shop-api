from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.application.auth import Auth
from app.application.profiles import Profiles
from app.domain.users import Unauthorized, User


def get_auth(request: Request) -> Auth:
    return request.app.state.container.auth


def get_profiles(request: Request) -> Profiles:
    return request.app.state.container.profiles


AuthService = Annotated[Auth, Depends(get_auth)]
ProfileService = Annotated[Profiles, Depends(get_profiles)]
Bearer = Annotated[
    HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
]


async def current_user(auth: AuthService, credentials: Bearer) -> User:
    if not credentials:
        raise Unauthorized("Bearer token required")
    return await auth.authenticate(credentials.credentials)


Current = Annotated[User, Depends(current_user)]
