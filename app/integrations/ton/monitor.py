from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.core.database import transaction
from app.integrations.ton.service import TonService
from app.models.ton import TonMonitoredTransaction
from app.repositories.ton_repository import TonRepository

logger = logging.getLogger(__name__)


class TonTransactionMonitor:
    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        service: TonService | None = None,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.service = service or TonService(settings)

    async def sync(self) -> list[TonMonitoredTransaction]:
        if not self.settings.ton_monitor_enabled or not self.service.configured():
            return []

        async with self.session_factory() as session:
            repo = TonRepository(session)
            state = await repo.get_state(self.settings.ton_network, self.settings.ton_destination_address)
            if state is None:
                state = await repo.create_state(self.settings.ton_network, self.settings.ton_destination_address)
                await session.flush()

            try:
                transfers = await self.service.fetch_incoming_transfers(limit=100)
            except Exception as exc:
                sanitized = str(exc)[:500]
                async with transaction(session):
                    state.last_error = sanitized
                    state.updated_at = datetime.now(UTC)
                logger.warning("TON monitor sync failed: %s", sanitized)
                raise

            observed: list[TonMonitoredTransaction] = []
            now = datetime.now(UTC)
            max_lt = state.last_logical_time or 0
            async with transaction(session):
                for transfer in transfers:
                    if state.last_logical_time is not None and transfer.logical_time <= state.last_logical_time:
                        continue
                    existing = await repo.get_by_hash(self.settings.ton_network, transfer.transaction_hash)
                    if existing is not None:
                        existing.last_checked_at = now
                        if existing.status == "observed" and existing.first_observed_at + _delta(self.settings.ton_finality_delay_seconds) <= now:
                            existing.status = "finalized"
                            existing.finalized_at = now
                        observed.append(existing)
                        max_lt = max(max_lt, transfer.logical_time)
                        continue
                    record = await repo.create_transaction(
                        network=self.settings.ton_network,
                        transaction_hash=transfer.transaction_hash,
                        logical_time=transfer.logical_time,
                        source_address=transfer.source_address,
                        destination_address=transfer.destination_address,
                        amount_nanotons=transfer.amount_nanotons,
                        comment=transfer.comment,
                        transaction_timestamp=datetime.fromtimestamp(transfer.transaction_timestamp, tz=UTC) if transfer.transaction_timestamp else None,
                        status="observed",
                        first_observed_at=now,
                        last_checked_at=now,
                    )
                    try:
                        from app.services.reporting_service import GroupReportingService

                        await GroupReportingService(session).enqueue_ton_report(record)
                    except Exception:
                        pass
                    observed.append(record)
                    max_lt = max(max_lt, transfer.logical_time)

                # Finalize older observed records
                for record in await repo.list_observed(self.settings.ton_network):
                    if record.first_observed_at + _delta(self.settings.ton_finality_delay_seconds) <= now:
                        record.status = "finalized"
                        record.finalized_at = now
                        record.last_checked_at = now

                if max_lt > 0:
                    state.last_logical_time = max_lt
                state.last_success_at = now
                state.last_error = None
                state.updated_at = now
            logger.info("TON monitor sync completed: %s new/observed transfers", len(observed))
            return observed

    async def status(self) -> dict[str, Any]:
        async with self.session_factory() as session:
            repo = TonRepository(session)
            state = await repo.get_state(self.settings.ton_network, self.settings.ton_destination_address)
            count = await repo.count(self.settings.ton_network)
            connectivity = await self.service.check_connectivity()
            return {
                "configured": self.service.configured(),
                "monitor_enabled": self.settings.ton_monitor_enabled,
                "network": self.settings.ton_network,
                "api_url": self.settings.toncenter_api_url,
                "destination_configured": bool(self.settings.ton_destination_address.strip()),
                "destination_masked": _mask(self.settings.ton_destination_address),
                "connectivity": connectivity,
                "last_success_at": state.last_success_at if state else None,
                "last_error": state.last_error if state else None,
                "last_logical_time": state.last_logical_time if state else None,
                "monitored_transactions": count,
            }


def _delta(seconds: int):
    from datetime import timedelta

    return timedelta(seconds=seconds)


def _mask(value: str) -> str:
    if not value:
        return "—"
    if len(value) <= 12:
        return value[:4] + "…" + value[-4:]
    return value[:8] + "…" + value[-6:]
