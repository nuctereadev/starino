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
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import DiscountKind, DiscountUsageStatus
from app.models.base import (
    BIGINT_FK,
    BIGINT_PK,
    Base,
    TimestampMixin,
    UTCDateTime,
    enum_column,
    utcnow,
)


class DiscountCode(TimestampMixin, Base):
    __tablename__ = "discount_codes"
    __table_args__ = (
        UniqueConstraint("code", name="uq_discount_codes_code"),
        CheckConstraint("percent IS NULL OR (percent >= 0 AND percent <= 100)", name="percent_range"),
        CheckConstraint("amount IS NULL OR amount > 0", name="fixed_amount_positive"),
        CheckConstraint("usage_limit IS NULL OR usage_limit > 0", name="usage_limit_positive"),
        CheckConstraint("per_user_limit > 0", name="per_user_limit_positive"),
        CheckConstraint("used_count >= 0", name="used_count_nonnegative"),
    )

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    kind: Mapped[DiscountKind] = mapped_column(enum_column(DiscountKind), nullable=False)
    percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    amount: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    min_order_amount: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    max_discount_amount: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    usage_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    per_user_limit: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    used_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    starts_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    owner_user_id: Mapped[int | None] = mapped_column(
        BIGINT_FK, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_by_admin_id: Mapped[int | None] = mapped_column(
        BIGINT_FK, ForeignKey("admins.id", ondelete="SET NULL"), nullable=True
    )
    category_id: Mapped[int | None] = mapped_column(
        BIGINT_FK, ForeignKey("product_categories.id", ondelete="SET NULL"), nullable=True
    )


class DiscountUsage(Base):
    __tablename__ = "discount_usages"
    __table_args__ = (
        UniqueConstraint("order_id", name="uq_discount_usages_order_id"),
        Index("ix_discount_usages_code_user", "discount_code_id", "user_id", "status"),
        CheckConstraint("amount >= 0", name="amount_nonnegative"),
    )

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    discount_code_id: Mapped[int] = mapped_column(
        BIGINT_FK, ForeignKey("discount_codes.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        BIGINT_FK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    order_id: Mapped[int] = mapped_column(
        BIGINT_FK, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[DiscountUsageStatus] = mapped_column(
        enum_column(DiscountUsageStatus), default=DiscountUsageStatus.RESERVED, nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False)
