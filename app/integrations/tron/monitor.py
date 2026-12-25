from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.core.database import transaction
from app.integrations.tron.service import TronService
from app.models import TronMonitoredTransaction
from app.repositories.tron_repository import TronRepository

logger = logging.getLogger(__name__)


class TronTransactionMonitor:
    def __init__(self, settings: Settings, session_factory: async_sessionmaker[AsyncSession], service=None) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.service = service or TronService(settings)

    async def sync(self) -> list[TronMonitoredTransaction]:
        if not self.settings.tron_payment_enabled or not self.service.configured():
            return []

        async with self.session_factory() as session:
            repo = TronRepository(session)
            state = await repo.get_state(self.settings.tron_network, self.settings.tron_asset, self.settings.tron_destination_address)
            if state is None:
                state = await repo.create_state(self.settings.tron_network, self.settings.tron_asset, self.settings.tron_destination_address)
                await session.flush()

            try:
                transfers = await self.service.fetch_incoming_transfers(limit=50)
            except Exception as exc:
                sanitized = str(exc)[:500]
                async with transaction(session):
                    state.last_error = sanitized
                    state.updated_at = datetime.now(UTC)
                logger.warning("TRON monitor sync failed: %s", sanitized)
                raise

            observed = []
            now = datetime.now(UTC)
            max_block = state.last_block_number or 0
            async with transaction(session):
                for transfer in transfers:
                    if state.last_block_number is not None and transfer.block_number is not None and transfer.block_number <= state.last_block_number:
                        continue
                    existing = await repo.get_by_txid(self.settings.tron_network, self.settings.tron_asset, transfer.txid)
                    if existing is not None:
                        existing.last_checked_at = now
                        existing.confirmations = max(existing.confirmations, transfer.block_number or 0)
                        if existing.status == "observed" and _finalized(existing, transfer, self.settings):
                            existing.status = "finalized"
                            existing.finalized_at = now
                        observed.append(existing)
                        if transfer.block_number is not None:
                            max_block = max(max_block, transfer.block_number)
                        continue
                    record = await repo.create_transaction(
                        network=self.settings.tron_network,
                        asset=self.settings.tron_asset.upper(),
                        txid=transfer.txid,
                        block_number=transfer.block_number,
                        confirmations=0,
                        source_address=transfer.source_address,
                        destination_address=transfer.destination_address,
                        amount_base=transfer.amount_base,
                        decimals=transfer.decimals,
                        transaction_timestamp=datetime.fromtimestamp(transfer.timestamp, tz=UTC) if transfer.timestamp else None,
                        status="observed",
                        first_observed_at=now,
                        last_checked_at=now,
                    )
                    observed.append(record)
                    if transfer.block_number is not None:
                        max_block = max(max_block, transfer.block_number)

                for record in await repo.list_observed(self.settings.tron_network, self.settings.tron_asset):
                    if _finalized(record, None, self.settings):
                        record.status = "finalized"
                        record.finalized_at = now
                        record.last_checked_at = now

                if max_block > 0:
                    state.last_block_number = max_block
                state.last_txid = transfers[0].txid if transfers else state.last_txid
                state.last_success_at = now
                state.last_error = None
                state.updated_at = now
            logger.info("TRON monitor sync completed: %s transfers", len(observed))
            return observed

    async def status(self) -> dict[str, Any]:
        async with self.session_factory() as session:
            repo = TronRepository(session)
            state = await repo.get_state(self.settings.tron_network, self.settings.tron_asset, self.settings.tron_destination_address)
            count = await repo.count(self.settings.tron_network, self.settings.tron_asset)
            service = TronService(self.settings)
            connectivity = await service.check_connectivity()
            return {
                "configured": service.configured(),
                "monitor_enabled": self.settings.tron_payment_enabled,
                "network": self.settings.tron_network,
                "asset": self.settings.tron_asset.upper(),
                "api_url": self.settings.trongrid_api_url,
                "destination_masked": _mask(self.settings.tron_destination_address),
                "connectivity": connectivity,
                "last_success_at": state.last_success_at if state else None,
                "last_error": state.last_error if state else None,
                "last_block_number": state.last_block_number if state else None,
                "monitored_transactions": count,
            }


def _finalized(record, transfer, settings) -> bool:
    # Conservative: finalize after delay even if confirmed by only_confirmed filter.
    from datetime import timedelta

    delay = timedelta(seconds=settings.tron_finality_delay_seconds)
    return record.first_observed_at + delay <= datetime.now(UTC)


def _mask(value: str) -> str:
    if not value:
        return "—"
    if len(value) <= 12:
        return value[:4] + "…" + value[-4:]
    return value[:8] + "…" + value[-6:]