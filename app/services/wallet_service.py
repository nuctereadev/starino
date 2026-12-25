from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import transaction
from app.core.enums import WalletDirection, WalletTransactionType
from app.core.exceptions import InsufficientFundsError, ValidationError
from app.models import Wallet, WalletTransaction
from app.models.base import utcnow
from app.repositories.wallet_repository import WalletRepository


@dataclass
class WalletMutation:
    wallet: Wallet
    transaction: WalletTransaction
    applied: bool


class WalletService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = WalletRepository(session)

    async def get(self, user_id: int) -> Wallet:
        async with transaction(self.session):
            wallet = await self.repo.get_or_create(user_id)
            await self.session.refresh(wallet)
            return wallet

    async def history(self, user_id: int, *, page: int = 0, per_page: int = 8):
        async with transaction(self.session):
            return await self.repo.transactions(user_id, offset=page * per_page, limit=per_page)

    async def _mutate(
        self,
        *,
        user_id: int,
        amount: int,
        transaction_type: WalletTransactionType,
        direction: WalletDirection,
        idempotency_key: str,
        description: str,
        reference_type: str | None = None,
        reference_id: str | None = None,
        admin_telegram_id: int | None = None,
        discount: bool = False,
        allow_negative: bool = False,
    ) -> WalletMutation:
        if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
            raise ValidationError("مبلغ تراکنش باید عدد صحیح مثبت باشد.")
        if not idempotency_key or len(idempotency_key) > 128:
            raise ValidationError("کلید یکتا نامعتبر است.")

        async with transaction(self.session):
            existing = await self.repo.get_transaction_by_key(idempotency_key)
            if existing is not None:
                wallet = await self.repo.get_by_user_id(user_id)
                assert wallet is not None
                return WalletMutation(wallet=wallet, transaction=existing, applied=False)

            wallet = await self.repo.get_or_create(user_id, lock=True)
            if discount:
                if direction == WalletDirection.DEBIT:
                    delta = -amount
                else:
                    delta = amount
                new_main = wallet.main_balance
                new_discount = wallet.discount_balance + delta
                if new_discount < 0:
                    raise InsufficientFundsError("موجودی تخفیف کافی نیست.")
            else:
                if direction == WalletDirection.DEBIT:
                    delta = -amount
                else:
                    delta = amount
                new_main = wallet.main_balance + delta
                new_discount = wallet.discount_balance
                if new_main < 0 and not allow_negative:
                    raise InsufficientFundsError()

            try:
                async with self.session.begin_nested():
                    wallet.main_balance = new_main
                    wallet.discount_balance = new_discount
                    ledger = await self.repo.add_transaction(
                        wallet_id=wallet.id,
                        user_id=user_id,
                        transaction_type=transaction_type,
                        direction=direction,
                        amount=amount,
                        balance_after=new_main,
                        discount_balance_after=new_discount,
                        reference_type=reference_type,
                        reference_id=reference_id,
                        idempotency_key=idempotency_key,
                        description=description[:500],
                        admin_telegram_id=admin_telegram_id,
                        created_at=utcnow(),
                    )
                    await self.session.flush()
            except IntegrityError:
                existing = await self.repo.get_transaction_by_key(idempotency_key)
                if existing is not None:
                    wallet = await self.repo.get_by_user_id(user_id)
                    assert wallet is not None
                    return WalletMutation(wallet=wallet, transaction=existing, applied=False)
                raise

            return WalletMutation(wallet=wallet, transaction=ledger, applied=True)

    async def credit(
        self,
        user_id: int,
        amount: int,
        *,
        transaction_type: WalletTransactionType,
        idempotency_key: str,
        description: str,
        reference_type: str | None = None,
        reference_id: str | None = None,
        admin_telegram_id: int | None = None,
    ) -> WalletMutation:
        return await self._mutate(
            user_id=user_id,
            amount=amount,
            transaction_type=transaction_type,
            direction=WalletDirection.CREDIT,
            idempotency_key=idempotency_key,
            description=description,
            reference_type=reference_type,
            reference_id=reference_id,
            admin_telegram_id=admin_telegram_id,
        )

    async def debit(
        self,
        user_id: int,
        amount: int,
        *,
        transaction_type: WalletTransactionType,
        idempotency_key: str,
        description: str,
        reference_type: str | None = None,
        reference_id: str | None = None,
        allow_negative: bool = False,
    ) -> WalletMutation:
        return await self._mutate(
            user_id=user_id,
            amount=amount,
            transaction_type=transaction_type,
            direction=WalletDirection.DEBIT,
            idempotency_key=idempotency_key,
            description=description,
            reference_type=reference_type,
            reference_id=reference_id,
            allow_negative=allow_negative,
        )

    async def discount_credit(
        self,
        user_id: int,
        amount: int,
        *,
        idempotency_key: str,
        description: str,
        transaction_type: WalletTransactionType = WalletTransactionType.DISCOUNT_CREDIT,
        reference_type: str | None = None,
        reference_id: str | None = None,
    ) -> WalletMutation:
        return await self._mutate(
            user_id=user_id,
            amount=amount,
            transaction_type=transaction_type,
            direction=WalletDirection.CREDIT,
            idempotency_key=idempotency_key,
            description=description,
            reference_type=reference_type,
            reference_id=reference_id,
            discount=True,
        )

    async def discount_debit(
        self,
        user_id: int,
        amount: int,
        *,
        idempotency_key: str,
        description: str,
        reference_type: str | None = None,
        reference_id: str | None = None,
    ) -> WalletMutation:
        return await self._mutate(
            user_id=user_id,
            amount=amount,
            transaction_type=WalletTransactionType.DISCOUNT_CONSUMPTION,
            direction=WalletDirection.DEBIT,
            idempotency_key=idempotency_key,
            description=description,
            reference_type=reference_type,
            reference_id=reference_id,
            discount=True,
        )

    async def get_transaction_by_key(self, key: str) -> WalletTransaction | None:
        return await self.repo.get_transaction_by_key(key)

    def _ensure_time(self, value: datetime | None = None) -> datetime:
        return value or utcnow()
