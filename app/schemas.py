from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
    model_validator,
)

from app.db import Role

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(Input):
    email: EmailStr
    password: SecretStr = Field(min_length=12, max_length=128)


class Names(Input):
    first_name: Name | None = None
    last_name: Name | None = None


class Signup(Credentials, Names):
    pass


class Patch(Names):
    @model_validator(mode="after")
    def require_change(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one name field")
        return self


class Profile(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    email: EmailStr
    first_name: str | None
    last_name: str | None
    role: Role
    is_verified: bool


class Verification(Input):
    code: SecretStr = Field(min_length=1, max_length=128)


class Refresh(Input):
    refresh_token: SecretStr = Field(min_length=1, max_length=2048)


class Tokens(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
