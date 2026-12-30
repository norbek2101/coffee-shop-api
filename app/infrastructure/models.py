from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}


class UserRow(Base):
    __tablename__ = "users"
    __table_args__ = (
        Index("ix_pending", "is_verified", "created_at"),
        CheckConstraint("role in ('admin','user')", name="valid_role"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    first_name: Mapped[str | None]
    last_name: Mapped[str | None]
    role: Mapped[str]
    created_at: Mapped[datetime]
    is_verified: Mapped[bool]
    code_digest: Mapped[str | None]
    sent_at: Mapped[datetime | None]
    attempts: Mapped[int]


class SessionRow(Base):
    __tablename__ = "refresh_sessions"
    jti: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[datetime] = mapped_column(index=True)


class MailRow(Base):
    __tablename__ = "verification_outbox"
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    email: Mapped[str]
    encrypted_code: Mapped[bytes]
    expires_at: Mapped[datetime]
    failures: Mapped[int]
    available_at: Mapped[datetime] = mapped_column(index=True)
