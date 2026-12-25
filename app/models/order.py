from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import (
    DeliveryMode,
    DeliveryStatus,
    OrderPaymentStatus,
    OrderStatus,
    ProductType,
    ReviewStatus,
)
from app.models.base import (
    BIGINT_FK,
    BIGINT_PK,
    JSON_TYPE,
    Base,
    TimestampMixin,
    UTCDateTime,
    enum_column,
    json_default,
)


class Order(TimestampMixin, Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("order_number", name="uq_orders_order_number"),
        UniqueConstraint("tracking_code", name="uq_orders_tracking_code"),
        UniqueConstraint("delivery_idempotency_key", name="uq_orders_delivery_idempotency_key"),
        UniqueConstraint("supplier_id", "external_order_id", name="uq_orders_supplier_external"),
        Index("ix_orders_user_created", "user_id", "created_at"),
        Index("ix_orders_status_created", "status", "created_at"),
        CheckConstraint("subtotal >= 0", name="subtotal_nonnegative"),
        CheckConstraint("discount_amount >= 0", name="discount_nonnegative"),
        CheckConstraint("store_credit_amount >= 0", name="store_credit_nonnegative"),
        CheckConstraint("total_amount >= 0", name="total_nonnegative"),
        CheckConstraint("cost_amount >= 0", name="cost_nonnegative"),
    )

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    order_number: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    tracking_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(
        BIGINT_FK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    status: Mapped[OrderStatus] = mapped_column(
        enum_column(OrderStatus), default=OrderStatus.AWAITING_PAYMENT, nullable=False, index=True
    )
    payment_status: Mapped[OrderPaymentStatus] = mapped_column(
        enum_column(OrderPaymentStatus), default=OrderPaymentStatus.UNPAID, nullable=False
    )
    delivery_status: Mapped[DeliveryStatus] = mapped_column(
        enum_column(DeliveryStatus), default=DeliveryStatus.PENDING, nullable=False
    )

    subtotal: Mapped[int] = mapped_column(BigInteger, nullable=False)
    discount_amount: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    store_credit_amount: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    total_amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    cost_amount: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    profit_amount: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)

    discount_code_id: Mapped[int | None] = mapped_column(
        BIGINT_FK, ForeignKey("discount_codes.id", ondelete="SET NULL"), nullable=True
    )
    payment_method: Mapped[str | None] = mapped_column(String(32), nullable=True)
    destination: Mapped[str] = mapped_column(String(512), nullable=False)
    destination_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    sales_channel: Mapped[str] = mapped_column(String(32), default="telegram_bot", server_default="telegram_bot", nullable=False)
    customer_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    delivery_mode: Mapped[DeliveryMode] = mapped_column(
        enum_column(DeliveryMode), default=DeliveryMode.MANUAL, nullable=False
    )
    supplier_id: Mapped[int | None] = mapped_column(
        BIGINT_FK, ForeignKey("suppliers.id", ondelete="SET NULL"), nullable=True
    )
    external_order_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    delivery_idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    delivery_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    delivery_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    admin_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    refunded_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    items = relationship("OrderItem", back_populates="order", lazy="selectin", cascade="all, delete-orphan")


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_nonnegative"),
        CheckConstraint("unit_cost >= 0", name="unit_cost_nonnegative"),
    )

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        BIGINT_FK, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int | None] = mapped_column(
        BIGINT_FK, ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True
    )
    product_name: Mapped[str] = mapped_column(String(160), nullable=False)
    product_type: Mapped[ProductType] = mapped_column(
        enum_column(ProductType), default=ProductType.DIGITAL, server_default="digital", nullable=False
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[int] = mapped_column(BigInteger, nullable=False)
    unit_cost: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    line_total: Mapped[int] = mapped_column(BigInteger, nullable=False)
    destination: Mapped[str] = mapped_column(String(512), nullable=False)
    extra: Mapped[dict] = mapped_column(JSON_TYPE, default=json_default, nullable=False)

    order = relationship("Order", back_populates="items")


class OrderStatusHistory(Base):
    __tablename__ = "order_status_history"
    __table_args__ = (Index("ix_order_status_history_order_created", "order_id", "created_at"),)

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        BIGINT_FK, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[OrderStatus] = mapped_column(enum_column(OrderStatus), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor_type: Mapped[str] = mapped_column(String(16), default="system", nullable=False)
    actor_user_id: Mapped[int | None] = mapped_column(BIGINT_FK, nullable=True)
    actor_admin_id: Mapped[int | None] = mapped_column(BIGINT_FK, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, index=True)


class CustomerReview(TimestampMixin, Base):
    __tablename__ = "customer_reviews"
    __table_args__ = (
        UniqueConstraint("order_id", name="uq_customer_reviews_order_id"),
        CheckConstraint("rating >= 1 AND rating <= 5", name="rating_range"),
    )

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BIGINT_FK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    order_id: Mapped[int] = mapped_column(
        BIGINT_FK, ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[ReviewStatus] = mapped_column(
        enum_column(ReviewStatus), default=ReviewStatus.PENDING, nullable=False, index=True
    )
    admin_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by_admin_id: Mapped[int | None] = mapped_column(
        BIGINT_FK, ForeignKey("admins.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
