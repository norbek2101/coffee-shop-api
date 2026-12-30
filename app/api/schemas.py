from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
    model_validator,
)

from app.domain.users import Role

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Input):
    email: EmailStr
    password: SecretStr = Field(min_length=8, max_length=128)


class Names(Input):
    first_name: Name | None = None
    last_name: Name | None = None


class Signup(Login, Names):
    pass


class Patch(Names):
    @model_validator(mode="after")
    def require_name(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one name field")
        return self


class Verification(Input):
    code: str = Field(pattern=r"^[0-9]{6}$", repr=False)


class Refresh(Input):
    refresh_token: SecretStr = Field(min_length=1, max_length=2048)


class Pair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"]


class Profile(Names):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    email: EmailStr
    role: Role
    is_verified: bool
    created_at: datetime
