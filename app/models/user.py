from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import UserVerificationStatus
from app.models.base import (
    BIGINT_FK,
    BIGINT_PK,
    Base,
    TimestampMixin,
    UTCDateTime,
    enum_column,
)


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("telegram_id", name="uq_users_telegram_id"),)

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    username: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    first_name: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    last_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    language_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    phone_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    phone_verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    blocked_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    verification_level: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    referral_code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    referred_by_id: Mapped[int | None] = mapped_column(BIGINT_FK, ForeignKey("users.id"), nullable=True)
    referral_level_id: Mapped[int | None] = mapped_column(
        BIGINT_FK, ForeignKey("referral_levels.id"), nullable=True
    )
    referral_points: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    terms_accepted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    wallet = relationship("Wallet", back_populates="user", uselist=False, lazy="selectin")


class UserVerification(TimestampMixin, Base):
    __tablename__ = "user_verifications"

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BIGINT_FK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    requested_level: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[UserVerificationStatus] = mapped_column(
        enum_column(UserVerificationStatus), default=UserVerificationStatus.PENDING, nullable=False, index=True
    )
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    admin_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by_admin_id: Mapped[int | None] = mapped_column(
        BIGINT_FK, ForeignKey("admins.id"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
