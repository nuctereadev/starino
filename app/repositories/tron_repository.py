from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import TronMonitoredTransaction, TronMonitorState


class TronRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_state(self, network: str, asset: str, destination_address: str) -> TronMonitorState | None:
        return (
            await self.session.execute(
                select(TronMonitorState).where(
                    TronMonitorState.network == network,
                    TronMonitorState.asset == asset,
                )
            )
        ).scalar_one_or_none()

    async def create_state(self, network: str, asset: str, destination_address: str) -> TronMonitorState:
        state = TronMonitorState(network=network, asset=asset, destination_address=destination_address)
        self.session.add(state)
        await self.session.flush()
        return state

    async def get_by_txid(self, network: str, asset: str, txid: str) -> TronMonitoredTransaction | None:
        return (
            await self.session.execute(
                select(TronMonitoredTransaction).where(
                    TronMonitoredTransaction.network == network,
                    TronMonitoredTransaction.asset == asset,
                    TronMonitoredTransaction.txid == txid,
                )
            )
        ).scalar_one_or_none()

    async def create_transaction(self, **values: Any) -> TronMonitoredTransaction:
        record = TronMonitoredTransaction(**values)
        self.session.add(record)
        await self.session.flush()
        return record

    async def list_observed(self, network: str, asset: str) -> list[TronMonitoredTransaction]:
        return list(
            (
                await self.session.execute(
                    select(TronMonitoredTransaction).where(
                        TronMonitoredTransaction.network == network,
                        TronMonitoredTransaction.asset == asset,
                        TronMonitoredTransaction.status == "observed",
                    )
                )
            ).scalars()
        )

    async def list_finalized(self, network: str, asset: str) -> list[TronMonitoredTransaction]:
        return list(
            (
                await self.session.execute(
                    select(TronMonitoredTransaction).where(
                        TronMonitoredTransaction.network == network,
                        TronMonitoredTransaction.asset == asset,
                        TronMonitoredTransaction.status == "finalized",
                    )
                )
            ).scalars()
        )

    async def count(self, network: str, asset: str) -> int:
        return int(
            (
                await self.session.execute(
                    select(func.count(TronMonitoredTransaction.id)).where(
                        TronMonitoredTransaction.network == network,
                        TronMonitoredTransaction.asset == asset,
                    )
                )
            ).scalar_one()
        )