from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import PointReason, ReferralCommissionStatus
from app.models.base import (
    BIGINT_FK,
    BIGINT_PK,
    Base,
    TimestampMixin,
    UTCDateTime,
    enum_column,
    utcnow,
)


class ReferralLevel(TimestampMixin, Base):
    __tablename__ = "referral_levels"
    __table_args__ = (
        UniqueConstraint("level_number", name="uq_referral_levels_level_number"),
        CheckConstraint("commission_percent >= 0 AND commission_percent <= 100", name="commission_range"),
        CheckConstraint("min_volume >= 0", name="min_volume_nonnegative"),
    )

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    level_number: Mapped[int] = mapped_column(Integer, nullable=False)
    name_fa: Mapped[str] = mapped_column(String(100), nullable=False)
    min_volume: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    max_volume: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    commission_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)


class ReferralRelationship(Base):
    __tablename__ = "referral_relationships"
    __table_args__ = (
        UniqueConstraint("referred_id", name="uq_referral_relationships_referred_id"),
        CheckConstraint("referrer_id <> referred_id", name="no_self_referral"),
    )

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    referrer_id: Mapped[int] = mapped_column(
        BIGINT_FK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    referred_id: Mapped[int] = mapped_column(
        BIGINT_FK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    source_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    qualified_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False, index=True)


class ReferralCommission(TimestampMixin, Base):
    __tablename__ = "referral_commissions"
    __table_args__ = (
        UniqueConstraint("order_id", name="uq_referral_commissions_order_id"),
        Index("ix_referral_commissions_referrer_status", "referrer_id", "status"),
        CheckConstraint("base_amount >= 0", name="base_nonnegative"),
        CheckConstraint("commission_amount >= 0", name="commission_nonnegative"),
    )

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    relationship_id: Mapped[int] = mapped_column(
        BIGINT_FK, ForeignKey("referral_relationships.id", ondelete="RESTRICT"), nullable=False
    )
    referrer_id: Mapped[int] = mapped_column(
        BIGINT_FK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    referred_id: Mapped[int] = mapped_column(
        BIGINT_FK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    order_id: Mapped[int] = mapped_column(
        BIGINT_FK, ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    base_amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    rate_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    commission_amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    points_awarded: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[ReferralCommissionStatus] = mapped_column(
        enum_column(ReferralCommissionStatus),
        default=ReferralCommissionStatus.ACCRUED,
        nullable=False,
        index=True,
    )
    claimable_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    claimed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    reversed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    reversal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class PointTransaction(Base):
    __tablename__ = "point_transactions"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_point_transactions_idempotency_key"),
        Index("ix_point_transactions_user_created", "user_id", "created_at"),
        CheckConstraint("amount <> 0", name="amount_nonzero"),
    )

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BIGINT_FK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    balance_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[PointReason] = mapped_column(enum_column(PointReason), nullable=False)
    reference_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    reference_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    description: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False, index=True)
