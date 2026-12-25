from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import TonMonitoredTransaction, TonMonitorState


class TonRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_state(self, network: str, destination_address: str) -> TonMonitorState | None:
        return (
            await self.session.execute(
                select(TonMonitorState).where(TonMonitorState.network == network)
            )
        ).scalar_one_or_none()

    async def create_state(self, network: str, destination_address: str) -> TonMonitorState:
        state = TonMonitorState(network=network, destination_address=destination_address)
        self.session.add(state)
        await self.session.flush()
        return state

    async def get_by_hash(self, network: str, transaction_hash: str) -> TonMonitoredTransaction | None:
        return (
            await self.session.execute(
                select(TonMonitoredTransaction).where(
                    TonMonitoredTransaction.network == network,
                    TonMonitoredTransaction.transaction_hash == transaction_hash,
                )
            )
        ).scalar_one_or_none()

    async def create_transaction(self, **values: Any) -> TonMonitoredTransaction:
        record = TonMonitoredTransaction(**values)
        self.session.add(record)
        await self.session.flush()
        return record

    async def list_observed(self, network: str) -> list[TonMonitoredTransaction]:
        return list(
            (
                await self.session.execute(
                    select(TonMonitoredTransaction).where(
                        TonMonitoredTransaction.network == network,
                        TonMonitoredTransaction.status == "observed",
                    )
                )
            ).scalars()
        )

    async def list_finalized(self, network: str) -> list[TonMonitoredTransaction]:
        return list(
            (
                await self.session.execute(
                    select(TonMonitoredTransaction).where(
                        TonMonitoredTransaction.network == network,
                        TonMonitoredTransaction.status == "finalized",
                    )
                )
            ).scalars()
        )

    async def count(self, network: str) -> int:
        return int(
            (
                await self.session.execute(
                    select(func.count(TonMonitoredTransaction.id)).where(
                        TonMonitoredTransaction.network == network
                    )
                )
            ).scalar_one()
        )
