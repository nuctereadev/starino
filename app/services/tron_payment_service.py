from __future__ import annotations

import random
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.database import transaction
from app.core.enums import PaymentMethod, PaymentStatus, WalletTransactionType
from app.core.exceptions import ConfigurationError, ValidationError
from app.integrations.tron.parser import contract_address_for_asset as _contract
from app.models import Payment
from app.repositories.payment_repository import PaymentRepository
from app.repositories.tron_repository import TronRepository
from app.services.settings_service import SettingsService
from app.services.wallet_service import WalletService
from app.utils.money import ceil_div


class TronPaymentService:
    def __init__(self, session: AsyncSession, settings=None) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.settings_service = SettingsService(session)
        self.payments = PaymentRepository(session)
        self.wallet = WalletService(session)

    async def available(self) -> bool:
        enabled = await self.settings_service.get_bool("payment_tron_enabled", self.settings.tron_payment_enabled)
        rate = await self.settings_service.get_int("tron_toman_rate", self.settings.tron_toman_rate)
        asset = await self.settings_service.get("tron_asset", self.settings.tron_asset)
        return bool(enabled and rate > 0 and self.settings.tron_destination_address.strip() and asset)

    async def _asset(self) -> str:
        asset = await self.settings_service.get("tron_asset", self.settings.tron_asset)
        return (asset or self.settings.tron_asset).upper()

    async def _rate(self) -> int:
        rate = await self.settings_service.get_int("tron_toman_rate", self.settings.tron_toman_rate)
        if rate <= 0:
            raise ConfigurationError("نرخ تبدیل TRON تنظیم نشده است.")
        return rate

    async def start_payment(self, user_id: int, amount_toman: int) -> tuple[Payment, str, int]:
        if amount_toman <= 0:
            raise ValidationError("مبلغ باید بزرگ‌تر از صفر باشد.")
        if not await self.available():
            raise ConfigurationError("پرداخت TRON هنوز پیکربندی نشده است.")
        asset = await self._asset()
        rate = await self._rate()
        decimals = 6
        base_amount = ceil_div(amount_toman * (10 ** decimals), rate)
        offset = random.SystemRandom().randint(1, 999)
        expected_base = base_amount + offset
        destination = self.settings.tron_destination_address.strip()
        contract = _contract(asset, self.settings.tron_network)
        async with transaction(self.session):
            payment = await self.payments.create(
                user_id=user_id,
                purpose="wallet_topup",
                method=PaymentMethod.TRON,
                provider="trongrid",
                amount=amount_toman,
                currency="IRT",
                status=PaymentStatus.PENDING,
                idempotency_key=f"tron_payment:{uuid.uuid4().hex}",
                provider_payload={
                    "expected_base": expected_base,
                    "asset": asset,
                    "destination": destination,
                    "contract": contract,
                    "decimals": decimals,
                    "rate": rate,
                },
                expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(minutes=30),
            )
        instructions = (
            f"شبکه: {self.settings.tron_network}\n"
            f"دارایی: {asset}\n"
            f"آدرس مقصد:\n{destination}\n\n"
            f"مبلغ دقیق: {expected_base / (10 ** decimals):.6f} {asset.split('_')[0]}\n"
            f"حداقل تأییدیه: {self.settings.tron_required_confirmations}\n\n"
            "پرداخت را با همین مبلغ دقیق ارسال کنید. پس از تأیید شبکه، موجودی شما به‌روزرسانی می‌شود."
        )
        return payment, instructions, expected_base

    async def process_finalized_payments(self) -> int:
        processed = 0
        records = await TronRepository(self.session).list_finalized(self.settings.tron_network, await self._asset())
        for record in records:
            try:
                async with transaction(self.session):
                    if await self._process_record(record):
                        processed += 1
            except Exception:
                pass
        return processed

    async def _process_record(self, record) -> bool:
        asset = await self._asset()
        if record.asset != asset:
            return False
        if record.status != "finalized":
            return False
        stmt = select(Payment).where(
            Payment.method == PaymentMethod.TRON,
            Payment.status == PaymentStatus.PENDING,
        )
        payments = list((await self.session.execute(stmt)).scalars())
        for payment in payments:
            payload = payment.provider_payload or {}
            if payload.get("asset") != record.asset:
                continue
            if payload.get("destination") != record.destination_address:
                continue
            if int(payload.get("expected_base", -1)) != record.amount_base:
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
                payment.admin_note = "پرداخت TRON پس از انقضا شناسایی شد."
                payload = dict(payload)
                payload["late_txid"] = record.txid
                payment.provider_payload = payload
                payment.transaction_hash = record.txid
                await self.session.flush()
                return False

            await self.wallet.credit(
                payment.user_id,
                payment.amount,
                transaction_type=WalletTransactionType.DEPOSIT,
                idempotency_key=f"tron_payment_credit:{payment.id}",
                description="پرداخت TRON",
                reference_type="payment",
                reference_id=str(payment.id),
            )
            payment.status = PaymentStatus.VERIFIED
            payment.verified_amount = payment.amount
            payment.verified_at = datetime.now(UTC).replace(tzinfo=None)
            payment.transaction_hash = record.txid
            payment.provider_ref = record.txid
            payment.external_id = str(record.block_number or "")
            payload = dict(payment.provider_payload or {})
            payload["tron_record_id"] = record.id
            payment.provider_payload = payload
            await self.session.flush()
            return True
        return False