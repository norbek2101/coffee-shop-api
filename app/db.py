from enum import StrEnum
from uuid import uuid4

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import ForeignKey, Index, event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")
    jwt_secret: SecretStr = Field(min_length=32)
    database_url: str = "sqlite+aiosqlite:///coffee.db"


settings = Settings()
engine = create_async_engine(settings.database_url, connect_args={"timeout": 10})
sessions = async_sessionmaker(engine, expire_on_commit=False)


@event.listens_for(engine.sync_engine, "connect")
def enable_constraints(connection, _):
    cursor = connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


async def session():
    async with sessions() as db:
        yield db


class Base(DeclarativeBase):
    pass


class Role(StrEnum):
    USER = "User"
    ADMIN = "Admin"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (Index("ix_pending", "is_verified", "created_at"),)
    id: Mapped[str] = mapped_column(primary_key=True, default=lambda: str(uuid4()))
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    first_name: Mapped[str | None]
    last_name: Mapped[str | None]
    role: Mapped[str] = mapped_column(default=Role.USER)
    is_verified: Mapped[bool] = mapped_column(default=False)
    verification_hash: Mapped[str | None] = mapped_column(unique=True)
    created_at: Mapped[int]


class RefreshSession(Base):
    __tablename__ = "refresh_sessions"
    jti: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[int] = mapped_column(index=True)
