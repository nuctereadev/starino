from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Wallet, WalletTransaction


class WalletRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_user_id(self, user_id: int, *, lock: bool = False) -> Wallet | None:
        stmt = select(Wallet).where(Wallet.user_id == user_id)
        if lock:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create(self, user_id: int) -> Wallet:
        wallet = Wallet(user_id=user_id, main_balance=0, discount_balance=0)
        self.session.add(wallet)
        await self.session.flush()
        return wallet

    async def get_or_create(self, user_id: int, *, lock: bool = False) -> Wallet:
        wallet = await self.get_by_user_id(user_id, lock=lock)
        if wallet is None:
            wallet = await self.create(user_id)
            await self.session.flush()
            if lock:
                wallet = await self.get_by_user_id(user_id, lock=True) or wallet
        return wallet

    async def get_transaction_by_key(self, key: str) -> WalletTransaction | None:
        return (
            await self.session.execute(
                select(WalletTransaction).where(WalletTransaction.idempotency_key == key)
            )
        ).scalar_one_or_none()

    async def add_transaction(self, **values) -> WalletTransaction:
        tx = WalletTransaction(**values)
        self.session.add(tx)
        await self.session.flush()
        return tx

    async def transactions(
        self, user_id: int, *, offset: int = 0, limit: int = 10
    ) -> tuple[list[WalletTransaction], int]:
        total = int(
            (
                await self.session.execute(
                    select(func.count(WalletTransaction.id)).where(WalletTransaction.user_id == user_id)
                )
            ).scalar_one()
        )
        rows = list(
            (
                await self.session.execute(
                    select(WalletTransaction)
                    .where(WalletTransaction.user_id == user_id)
                    .order_by(WalletTransaction.created_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
            ).scalars()
        )
        return rows, total

    async def totals(self) -> dict[str, int]:
        row = (
            await self.session.execute(
                select(
                    func.coalesce(func.sum(Wallet.main_balance), 0),
                    func.coalesce(func.sum(Wallet.discount_balance), 0),
                )
            )
        ).one()
        return {"main": int(row[0]), "discount": int(row[1])}
