from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import DeliveryMode, DestinationKind, ProductType, SupplierAdapterType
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


class Supplier(TimestampMixin, Base):
    __tablename__ = "suppliers"
    __table_args__ = (UniqueConstraint("code", name="uq_suppliers_code"),)

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    adapter_type: Mapped[SupplierAdapterType] = mapped_column(
        enum_column(SupplierAdapterType), default=SupplierAdapterType.MANUAL, nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    credentials_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    config: Mapped[dict] = mapped_column(JSON_TYPE, default=json_default, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class ProductCategory(TimestampMixin, Base):
    __tablename__ = "product_categories"
    __table_args__ = (UniqueConstraint("slug", name="uq_product_categories_slug"),)

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    title_fa: Mapped[str] = mapped_column(String(120), nullable=False)
    description_fa: Mapped[str] = mapped_column(Text, default="", nullable=False)
    icon: Mapped[str] = mapped_column(String(16), default="🛍", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    products = relationship("Product", back_populates="category", lazy="selectin")


class Product(TimestampMixin, Base):
    __tablename__ = "products"
    __table_args__ = (
        Index("ix_products_category_active", "category_id", "is_active"),
        CheckConstraint("price >= 0", name="price_nonnegative"),
        CheckConstraint("cost_price >= 0", name="cost_nonnegative"),
        CheckConstraint("min_quantity >= 1", name="min_quantity_positive"),
        CheckConstraint("max_quantity >= min_quantity", name="quantity_range_valid"),
    )

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    category_id: Mapped[int] = mapped_column(
        BIGINT_FK, ForeignKey("product_categories.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[int | None] = mapped_column(
        BIGINT_FK, ForeignKey("suppliers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    name_fa: Mapped[str] = mapped_column(String(160), nullable=False)
    description_fa: Mapped[str] = mapped_column(Text, default="", nullable=False)
    product_type: Mapped[ProductType] = mapped_column(
        enum_column(ProductType), default=ProductType.DIGITAL, server_default="digital", nullable=False, index=True
    )
    price: Mapped[int] = mapped_column(BigInteger, nullable=False)
    cost_price: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    min_quantity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    max_quantity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    destination_kind: Mapped[DestinationKind] = mapped_column(
        enum_column(DestinationKind), default=DestinationKind.TELEGRAM_USERNAME, nullable=False
    )
    destination_label_fa: Mapped[str] = mapped_column(
        String(160), default="نام کاربری تلگرام مقصد", nullable=False
    )
    destination_help_fa: Mapped[str] = mapped_column(Text, default="", nullable=False)
    delivery_mode: Mapped[DeliveryMode] = mapped_column(
        enum_column(DeliveryMode), default=DeliveryMode.MANUAL, nullable=False
    )
    external_code: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    extra: Mapped[dict] = mapped_column(JSON_TYPE, default=json_default, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    category = relationship("ProductCategory", back_populates="products", lazy="joined")
    supplier = relationship("Supplier", lazy="joined")
