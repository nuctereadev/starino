from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import SupportSenderType, SupportTicketStatus
from app.models.base import (
    BIGINT_FK,
    BIGINT_PK,
    Base,
    TimestampMixin,
    UTCDateTime,
    enum_column,
    utcnow,
)


class SupportTicket(TimestampMixin, Base):
    __tablename__ = "support_tickets"
    __table_args__ = (
        UniqueConstraint("ticket_number", name="uq_support_tickets_ticket_number"),
        Index("ix_support_tickets_status_updated", "status", "updated_at"),
    )

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    ticket_number: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(
        BIGINT_FK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[SupportTicketStatus] = mapped_column(
        enum_column(SupportTicketStatus), default=SupportTicketStatus.OPEN, nullable=False, index=True
    )
    priority: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    assigned_admin_id: Mapped[int | None] = mapped_column(
        BIGINT_FK, ForeignKey("admins.id", ondelete="SET NULL"), nullable=True
    )
    last_message_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class SupportMessage(Base):
    __tablename__ = "support_messages"
    __table_args__ = (Index("ix_support_messages_ticket_created", "ticket_id", "created_at"),)

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    ticket_id: Mapped[int] = mapped_column(
        BIGINT_FK, ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sender_type: Mapped[SupportSenderType] = mapped_column(enum_column(SupportSenderType), nullable=False)
    sender_user_id: Mapped[int | None] = mapped_column(BIGINT_FK, nullable=True)
    sender_admin_id: Mapped[int | None] = mapped_column(BIGINT_FK, nullable=True)
    sender_telegram_id: Mapped[int | None] = mapped_column(BIGINT_FK, nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    telegram_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False, index=True)
