from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.database import transaction
from app.core.enums import PaymentMethod, PaymentStatus, WalletTransactionType
from app.core.exceptions import ConfigurationError, ValidationError
from app.models import Payment
from app.repositories.payment_repository import PaymentRepository
from app.repositories.ton_repository import TonRepository
from app.services.settings_service import SettingsService
from app.services.wallet_service import WalletService
from app.utils.money import ceil_div


class TonPaymentService:
    def __init__(self, session: AsyncSession, settings=None) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.settings_service = SettingsService(session)
        self.payments = PaymentRepository(session)
        self.wallet = WalletService(session)

    async def available(self) -> bool:
        enabled = await self.settings_service.get_bool("payment_ton_enabled", self.settings.payment_ton_enabled)
        rate = await self.settings_service.get_int("ton_toman_rate", self.settings.ton_toman_rate)
        return bool(enabled and rate > 0 and self.settings.ton_destination_address.strip())

    async def _rate(self) -> int:
        rate = await self.settings_service.get_int("ton_toman_rate", self.settings.ton_toman_rate)
        if rate <= 0:
            raise ConfigurationError("نرخ تبدیل TON تنظیم نشده است.")
        return rate

    async def start_payment(self, user_id: int, amount_toman: int) -> tuple[Payment, str, int]:
        if amount_toman <= 0:
            raise ValidationError("مبلغ باید بزرگ‌تر از صفر باشد.")
        if not await self.available():
            raise ConfigurationError("پرداخت TON هنوز پیکربندی نشده است.")
        rate = await self._rate()
        # nanotons = ceil(amount_toman / rate * 1e9)
        expected_nanotons = ceil_div(amount_toman * 1_000_000_000, rate)
        destination = self.settings.ton_destination_address.strip()
        comment = f"STARINO-{uuid.uuid4().hex[:12].upper()}"
        async with transaction(self.session):
            payment = await self.payments.create(
                user_id=user_id,
                purpose="wallet_topup",
                method=PaymentMethod.TON,
                provider="toncenter",
                amount=amount_toman,
                currency="IRT",
                status=PaymentStatus.PENDING,
                idempotency_key=f"ton_payment:{uuid.uuid4().hex}",
                provider_payload={
                    "expected_nanotons": expected_nanotons,
                    "comment": comment,
                    "destination": destination,
                    "rate": rate,
                },
                expires_at=datetime.now(UTC).replace(tzinfo=None) + __import__("datetime").timedelta(minutes=30),
            )
        instructions = (
            f"آدرس مقصد:\n{destination}\n\n"
            f"مبلغ دقیق: {expected_nanotons / 1_000_000_000:.9f} TON\n"
            f"متن یادداشت (Memo): {comment}\n\n"
            "پرداخت را با همین مبلغ و یادداشت ارسال کنید. پس از تأیید شبکه، موجودی شما به‌روزرسانی می‌شود."
        )
        return payment, instructions, expected_nanotons

    async def process_finalized_payments(self) -> int:
        processed = 0
        records = await TonRepository(self.session).list_finalized(self.settings.ton_network)
        for record in records:
            try:
                async with transaction(self.session):
                    if await self._process_record(record):
                        processed += 1
            except Exception:
                pass
        return processed

    async def _process_record(self, record) -> bool:
        stmt = select(Payment).where(
            Payment.method == PaymentMethod.TON,
            Payment.status == PaymentStatus.PENDING,
        )
        payments = list((await self.session.execute(stmt)).scalars())
        for payment in payments:
            payload = payment.provider_payload or {}
            if payload.get("comment") != record.comment:
                continue
            if payload.get("destination") != record.destination_address:
                continue
            if int(payload.get("expected_nanotons", -1)) != record.amount_nanotons:
                continue
            if payment.status == PaymentStatus.VERIFIED:
                continue

            now = datetime.now(UTC).replace(tzinfo=None)
            expires_at = payment.expires_at
            transaction_time = record.transaction_timestamp
            if transaction_time is not None and transaction_time.tzinfo is not None:
                transaction_time = transaction_time.replace(tzinfo=None)
            late = False
            if expires_at is not None and now > expires_at:
                if transaction_time is None or transaction_time > expires_at:
                    late = True

            if late:
                payment.status = PaymentStatus.EXPIRED
                payment.admin_note = "پرداخت TON پس از انقضا شناسایی شد."
                payload = dict(payload)
                payload["late_transaction_hash"] = record.transaction_hash
                payment.provider_payload = payload
                payment.transaction_hash = record.transaction_hash
                await self.session.flush()
                return False

            await self.wallet.credit(
                payment.user_id,
                payment.amount,
                transaction_type=WalletTransactionType.DEPOSIT,
                idempotency_key=f"ton_payment_credit:{payment.id}",
                description="پرداخت TON",
                reference_type="payment",
                reference_id=str(payment.id),
            )
            payment.status = PaymentStatus.VERIFIED
            payment.verified_amount = payment.amount
            payment.verified_at = datetime.now(UTC).replace(tzinfo=None)
            payment.transaction_hash = record.transaction_hash
            payment.provider_ref = record.transaction_hash
            payment.external_id = str(record.logical_time)
            payload = dict(payment.provider_payload or {})
            payload["ton_record_id"] = record.id
            payment.provider_payload = payload
            await self.session.flush()
            return True
        return False