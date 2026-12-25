from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import (
    BIGINT_PK,
    Base,
    UTCDateTime,
    utcnow,
)


class TonMonitoredTransaction(Base):
    """Read-only record of a native TON transfer observed by the monitor."""

    __tablename__ = "ton_monitored_transactions"
    __table_args__ = (
        UniqueConstraint("network", "transaction_hash", name="uq_ton_tx_network_hash"),
        Index("ix_ton_tx_destination", "destination_address"),
        Index("ix_ton_tx_observed", "first_observed_at"),
        CheckConstraint("amount_nanotons >= 0", name="amount_nonnegative"),
    )

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    network: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    transaction_hash: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    logical_time: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_address: Mapped[str | None] = mapped_column(String(128), nullable=True)
    destination_address: Mapped[str] = mapped_column(String(128), nullable=False)
    amount_nanotons: Mapped[int] = mapped_column(BigInteger, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    transaction_timestamp: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="observed", nullable=False, index=True)
    first_observed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    last_checked_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    finalized_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    report_status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)
    report_message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    reported_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    report_error: Mapped[str | None] = mapped_column(String(500), nullable=True)


class TonMonitorState(Base):
    """Persistent cursor/checkpoint for the TON monitor."""

    __tablename__ = "ton_monitor_state"

    network: Mapped[str] = mapped_column(String(16), primary_key=True)
    destination_address: Mapped[str] = mapped_column(String(128), nullable=False)
    last_logical_time: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    last_transaction_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False)
