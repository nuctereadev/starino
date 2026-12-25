from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import BIGINT_PK, Base, UTCDateTime, utcnow


class TronMonitoredTransaction(Base):
    __tablename__ = "tron_monitored_transactions"
    __table_args__ = (
        UniqueConstraint("network", "asset", "txid", name="uq_tron_tx_network_asset_txid"),
        Index("ix_tron_tx_destination", "destination_address"),
        Index("ix_tron_tx_observed", "first_observed_at"),
        CheckConstraint("amount_base >= 0", name="amount_nonnegative"),
    )

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    network: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    asset: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    txid: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    block_number: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    confirmations: Mapped[int] = mapped_column(default=0, nullable=False)
    source_address: Mapped[str | None] = mapped_column(String(128), nullable=True)
    destination_address: Mapped[str] = mapped_column(String(128), nullable=False)
    amount_base: Mapped[int] = mapped_column(BigInteger, nullable=False)
    decimals: Mapped[int] = mapped_column(default=6, nullable=False)
    transaction_timestamp: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="observed", nullable=False, index=True)
    first_observed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    last_checked_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    finalized_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class TronMonitorState(Base):
    __tablename__ = "tron_monitor_state"

    network: Mapped[str] = mapped_column(String(16), primary_key=True)
    asset: Mapped[str] = mapped_column(String(16), primary_key=True)
    destination_address: Mapped[str] = mapped_column(String(128), nullable=False)
    last_block_number: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    last_txid: Mapped[str | None] = mapped_column(String(128), nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False)
