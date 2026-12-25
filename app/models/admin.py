from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import AdminRole
from app.models.base import (
    BIGINT_FK,
    BIGINT_PK,
    JSON_TYPE,
    Base,
    TimestampMixin,
    UTCDateTime,
    enum_column,
    json_default,
    utcnow,
)


class Admin(TimestampMixin, Base):
    __tablename__ = "admins"
    __table_args__ = (UniqueConstraint("telegram_id", name="uq_admins_telegram_id"),)

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    role: Mapped[AdminRole] = mapped_column(
        enum_column(AdminRole), default=AdminRole.ADMIN, nullable=False
    )
    title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by_admin_id: Mapped[int | None] = mapped_column(
        BIGINT_FK, ForeignKey("admins.id", ondelete="SET NULL"), nullable=True
    )


class AdminAuditLog(Base):
    __tablename__ = "admin_audit_logs"
    __table_args__ = (
        Index("ix_admin_audit_logs_admin_created", "admin_telegram_id", "created_at"),
        Index("ix_admin_audit_logs_entity", "entity_type", "entity_id"),
    )

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    admin_id: Mapped[int | None] = mapped_column(
        BIGINT_FK, ForeignKey("admins.id", ondelete="SET NULL"), nullable=True
    )
    admin_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    payload: Mapped[dict] = mapped_column(JSON_TYPE, default=json_default, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False, index=True)
