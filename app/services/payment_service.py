from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from decimal import ROUND_CEILING, Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.database import transaction
from app.core.enums import (
    OrderStatus,
    PaymentMethod,
    PaymentPurpose,
    PaymentStatus,
    WalletTransactionType,
)
from app.core.exceptions import (
    ConfigurationError,
    DuplicateOperationError,
    InsufficientFundsError,
    InvalidStateError,
    NotFoundError,
    PaymentError,
    PaymentVerificationError,
    StarinoError,
    ValidationError,
)
from app.integrations.payments.base import (
    PaymentCreateContext,
    PaymentProvider,
    PaymentProviderError,
    VerifiedPayment,
)
from app.integrations.payments.registry import get_payment_provider
from app.models import Payment
from app.models.base import utcnow
from app.repositories.order_repository import OrderRepository
from app.repositories.payment_repository import PaymentRepository
from app.repositories.user_repository import UserRepository
from app.repositories.wallet_repository import WalletRepository
from app.services.order_service import OrderService
from app.services.settings_service import SettingsService
from app.services.wallet_service import WalletService
from app.utils.money import ceil_div

logger = logging.getLogger(__name__)

ProviderResolver = Callable[[str, Settings], PaymentProvider]

_SAFE_RAW_KEYS = {
    "status",
    "payment_status",
    "ref_id",
    "code",
    "payment_id",
    "invoice_id",
    "pay_currency",
    "actually_paid",
    "price_amount",
    "pay_address",
    "error_code",
}


@dataclass
class PaymentStart:
    payment: Payment
    payment_url: str | None = None


@dataclass
class SettlementResult:
    payment: Payment
    success: bool
    credited_amount: int = 0
    already_verified: bool = False
    order_id: int | None = None
    order_settled: bool = False
    error: str | None = None


class PaymentService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        *,
        provider_resolver: ProviderResolver | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.provider_resolver = provider_resolver or get_payment_provider
        self.repo = PaymentRepository(session)
        self.orders = OrderRepository(session)
        self.users = UserRepository(session)
        self.wallets = WalletRepository(session)
        self.settings_service = SettingsService(session)
        self.wallet = WalletService(session)

    # ------------------------------------------------------------------ setup
    async def available_methods(self) -> dict[PaymentMethod, bool]:
        manual = await self.settings_service.manual_payment_configured()
        online = (
            self.settings.payment_zarinpal_enabled
            and bool(self.settings.payment_zarinpal_merchant_id)
            and bool(self.settings.public_base_url)
            and await self.settings_service.get_bool("payment_online_enabled", True)
        )
        crypto = (
            self.settings.payment_crypto_enabled
            and bool(self.settings.nowpayments_api_key.get_secret_value())
            and bool(self.settings.nowpayments_ipn_secret.get_secret_value())
            and bool(self.settings.public_base_url)
            and await self.settings_service.get_int("crypto_usd_toman_rate", 0) > 0
            and await self.settings_service.get_bool("payment_crypto_enabled", True)
        )
        ton = await self._ton_available()
        stars = await self._stars_available()
        tron = await self._tron_available()
        return {
            PaymentMethod.WALLET: True,
            PaymentMethod.MANUAL_RIAL: manual,
            PaymentMethod.ONLINE_GATEWAY: online,
            PaymentMethod.CRYPTO: crypto,
            PaymentMethod.TON: ton,
            PaymentMethod.STARS: stars,
            PaymentMethod.TRON: tron,
        }

    async def _ton_available(self) -> bool:
        enabled = await self.settings_service.get_bool("payment_ton_enabled", self.settings.payment_ton_enabled)
        rate = await self.settings_service.get_int("ton_toman_rate", self.settings.ton_toman_rate)
        return bool(enabled and rate > 0 and self.settings.ton_destination_address.strip())

    async def _stars_available(self) -> bool:
        enabled = await self.settings_service.get_bool("payment_stars_enabled", self.settings.payment_stars_enabled)
        rate = await self.settings_service.get_int("stars_toman_rate", self.settings.stars_toman_rate)
        return bool(enabled and rate > 0)

    async def _tron_available(self) -> bool:
        from app.services.tron_payment_service import TronPaymentService

        return await TronPaymentService(self.session, self.settings).available()

    def _provider_for_method(self, method: PaymentMethod) -> tuple[str, PaymentProvider]:
        code = {
            PaymentMethod.ONLINE_GATEWAY: "zarinpal",
            PaymentMethod.CRYPTO: "nowpayments",
        }.get(method)
        if code is None:
            raise ValidationError("روش پرداخت انتخاب‌شده پشتیبانی نمی‌شود.")
        provider = self.provider_resolver(code, self.settings)
        return code, provider

    async def _validate_topup_amount(self, amount: int) -> None:
        minimum = await self.settings_service.get_int("min_topup", 50_000)
        maximum = await self.settings_service.get_int("max_topup", 100_000_000)
        if amount < minimum:
            raise ValidationError(f"حداقل مبلغ افزایش موجودی {minimum:,} تومان است.")
        if amount > maximum:
            raise ValidationError(f"حداکثر مبلغ افزایش موجودی {maximum:,} تومان است.")

    async def order_shortfall(self, order_id: int, user_id: int) -> tuple[int, Any]:
        order = await self.orders.get_by_id(order_id)
        if order is None or order.user_id != user_id:
            raise NotFoundError("سفارش پیدا نشد.")
        if order.status != OrderStatus.AWAITING_PAYMENT:
            raise InvalidStateError("این سفارش در وضعیت قابل پرداخت نیست.")
        wallet = await self.wallets.get_or_create(user_id)
        return max(0, order.total_amount - wallet.main_balance), order

    async def _create_payment_record(
        self,
        *,
        user_id: int,
        amount: int,
        purpose: PaymentPurpose,
        method: PaymentMethod,
        provider: str,
        order_id: int | None,
        idempotency_key: str,
        initial_payload: dict[str, Any] | None = None,
        status: PaymentStatus = PaymentStatus.PENDING,
        provider_ref: str | None = None,
        external_id: str | None = None,
        receipt_file_id: str | None = None,
        receipt_file_type: str | None = None,
        payer_note: str | None = None,
    ) -> Payment:
        return await self.repo.create(
            user_id=user_id,
            order_id=order_id,
            purpose=purpose,
            method=method,
            provider=provider,
            amount=amount,
            currency="IRT",
            status=status,
            provider_ref=provider_ref,
            external_id=external_id,
            idempotency_key=idempotency_key,
            provider_payload=initial_payload or {},
            receipt_file_id=receipt_file_id,
            receipt_file_type=receipt_file_type,
            payer_note=payer_note,
            expires_at=utcnow() + timedelta(minutes=30),
        )

    # -------------------------------------------------------------- online flow
    async def start_online(
        self,
        *,
        user_id: int,
        method: PaymentMethod,
        amount: int | None = None,
        order_id: int | None = None,
    ) -> PaymentStart:
        if method not in {PaymentMethod.ONLINE_GATEWAY, PaymentMethod.CRYPTO}:
            raise ValidationError("روش پرداخت آنلاین معتبر نیست.")
        options = await self.available_methods()
        if not options.get(method):
            raise ConfigurationError("این روش پرداخت هنوز توسط مدیر پیکربندی نشده است.")
        code, provider = self._provider_for_method(method)

        async with transaction(self.session):
            purpose = PaymentPurpose.ORDER_SETTLEMENT if order_id else PaymentPurpose.WALLET_TOPUP
            if order_id is not None:
                shortfall, order = await self.order_shortfall(order_id, user_id)
                if shortfall <= 0:
                    raise ValidationError("موجودی کیف پول شما برای این سفارش کافی است؛ از پرداخت کیف پول استفاده کنید.")
                amount = shortfall
                existing = await self.repo.pending_for_order(order_id, method=method)
                for pending in existing:
                    if pending.status == PaymentStatus.PENDING and pending.payment_url:
                        return PaymentStart(payment=pending, payment_url=pending.payment_url)
                    if pending.status == PaymentStatus.PENDING:
                        pending.status = PaymentStatus.EXPIRED
                order.payment_method = method.value
            if amount is None:
                raise ValidationError("مبلغ پرداخت مشخص نیست.")
            if purpose == PaymentPurpose.WALLET_TOPUP:
                await self._validate_topup_amount(amount)

            fiat_amount: Decimal | None = None
            rate = await self.settings_service.get_int("crypto_usd_toman_rate", 0)
            if method == PaymentMethod.CRYPTO:
                if rate <= 0:
                    raise ConfigurationError("نرخ تبدیل رمزارز توسط مدیر تنظیم نشده است.")
                fiat_amount = (Decimal(amount) / Decimal(rate)).quantize(
                    Decimal("0.01"), rounding=ROUND_CEILING
                )
                if fiat_amount < Decimal("1.00"):
                    fiat_amount = Decimal("1.00")

            payment = await self._create_payment_record(
                user_id=user_id,
                amount=amount,
                purpose=purpose,
                method=method,
                provider=code,
                order_id=order_id,
                idempotency_key=f"online:{uuid.uuid4().hex}",
                initial_payload={
                    "expected_fiat_amount": str(fiat_amount) if fiat_amount is not None else None,
                    "toman_rate": rate if method == PaymentMethod.CRYPTO else None,
                },
            )
            payment_id = payment.id
            public_id = str(payment.public_id)
            order_number = order.order_number if order_id else None

        base = self.settings.public_base_url
        callback_path = "/payments/zarinpal/callback" if code == "zarinpal" else "/payments/nowpayments/ipn"
        bot_link = f"https://t.me/{self.settings.bot_username}" if self.settings.bot_username else base
        context = PaymentCreateContext(
            public_id=public_id,
            amount_toman=amount,
            description=f"STARINO payment {public_id[:8]}",
            callback_url=f"{base}{callback_path}",
            success_url=bot_link,
            cancel_url=bot_link,
            order_number=order_number,
            fiat_amount=fiat_amount,
            fiat_currency=self.settings.crypto_price_currency,
        )
        # The provider call happens outside the database transaction.
        try:
            initiation = await provider.create(payment, context)
        except PaymentProviderError as exc:
            logger.warning("payment provider create failed provider=%s payment=%s", code, payment_id)
            async with transaction(self.session):
                failed = await self.repo.get_by_id(payment_id, lock=True)
                if failed is not None:
                    failed.status = PaymentStatus.FAILED
                    failed.admin_note = str(exc)[:500]
            raise PaymentError("ایجاد پرداخت ناموفق بود. لطفاً دوباره تلاش کنید.") from exc

        async with transaction(self.session):
            current = await self.repo.get_by_id(payment_id, lock=True)
            assert current is not None
            current.provider_ref = initiation.provider_ref
            current.external_id = initiation.external_id or initiation.provider_ref
            current.payment_url = initiation.payment_url
            current.pay_address = initiation.pay_address
            current.pay_amount = initiation.pay_amount
            current.pay_currency = initiation.pay_currency
            payload = dict(current.provider_payload or {})
            payload.update({k: v for k, v in initiation.raw.items() if k in _SAFE_RAW_KEYS | {"invoice_id"}})
            current.provider_payload = payload
            current.expires_at = utcnow() + timedelta(minutes=30)
            return PaymentStart(payment=current, payment_url=current.payment_url)

    # --------------------------------------------------------------- manual flow
    async def create_manual_receipt(
        self,
        *,
        user_id: int,
        amount: int | None,
        order_id: int | None = None,
        receipt_file_id: str,
        receipt_file_type: str,
        payer_note: str | None = None,
    ) -> Payment:
        if not await self.settings_service.manual_payment_configured():
            raise ConfigurationError("پرداخت کارت‌به‌کارت هنوز توسط مدیر پیکربندی نشده است.")
        if not receipt_file_id or receipt_file_type not in {"photo", "document"}:
            raise ValidationError("رسید پرداخت باید تصویر یا فایل باشد.")
        payer_note = (payer_note or "").strip()[:500] or None
        async with transaction(self.session):
            purpose = PaymentPurpose.ORDER_SETTLEMENT if order_id else PaymentPurpose.WALLET_TOPUP
            if order_id is not None:
                shortfall, order = await self.order_shortfall(order_id, user_id)
                if shortfall <= 0:
                    raise ValidationError("موجودی کیف پول شما کافی است؛ از پرداخت کیف پول استفاده کنید.")
                existing = await self.repo.pending_for_order(order_id)
                if any(payment.status == PaymentStatus.AWAITING_REVIEW for payment in existing):
                    raise ValidationError("برای این سفارش قبلاً رسید ارسال کرده‌اید؛ منتظر بررسی مدیر باشید.")
                for pending in existing:
                    if pending.status == PaymentStatus.PENDING:
                        pending.status = PaymentStatus.EXPIRED
                amount = shortfall
                order.payment_method = PaymentMethod.MANUAL_RIAL.value
            if amount is None:
                raise ValidationError("مبلغ پرداخت مشخص نیست.")
            if purpose == PaymentPurpose.WALLET_TOPUP:
                await self._validate_topup_amount(amount)
            payment = await self._create_payment_record(
                user_id=user_id,
                amount=amount,
                purpose=purpose,
                method=PaymentMethod.MANUAL_RIAL,
                provider="manual",
                order_id=order_id,
                idempotency_key=f"manual:{uuid.uuid4().hex}",
                status=PaymentStatus.AWAITING_REVIEW,
                receipt_file_id=receipt_file_id,
                receipt_file_type=receipt_file_type,
                payer_note=payer_note,
            )
            payment.expires_at = None
            return payment

    # ----------------------------------------------------------- verification flow
    async def _find_payment_for_redirect(self, provider: str, payload: dict[str, Any]) -> Payment | None:
        authority = str(payload.get("Authority") or payload.get("authority") or "")
        if not authority:
            return None
        return await self.repo.get_by_provider_ref(provider, authority)

    async def _find_payment_for_webhook(self, payload: dict[str, Any]) -> Payment | None:
        order_id = payload.get("order_id")
        if order_id:
            try:
                payment = await self.repo.get_by_public_id(uuid.UUID(str(order_id)))
                if payment is not None:
                    return payment
            except (ValueError, AttributeError):
                pass
        invoice_id = payload.get("invoice_id")
        if invoice_id:
            return await self.repo.get_by_provider_ref("nowpayments", str(invoice_id))
        return None

    async def verify_redirect(self, provider_code: str, payload: dict[str, Any]) -> SettlementResult:
        payment = await self._find_payment_for_redirect(provider_code, payload)
        if payment is None:
            raise PaymentVerificationError("تراکنش پرداخت پیدا نشد.")
        if payment.provider != provider_code:
            raise PaymentVerificationError("درگاه پرداخت تراکنش مطابقت ندارد.")
        if payment.status == PaymentStatus.VERIFIED:
            return SettlementResult(payment=payment, success=True, already_verified=True, order_id=payment.order_id)
        provider = self.provider_resolver(provider_code, self.settings)
        try:
            verified = await provider.verify_redirect(payment, payload)
        except PaymentProviderError as exc:
            logger.warning("payment verify provider error provider=%s payment=%s", provider_code, payment.id)
            raise PaymentError("ارتباط با درگاه پرداخت ناموفق بود؛ لطفاً بعداً بررسی کنید.") from exc
        event_key = f"redirect:{provider_code}:{payment.provider_ref}:{payload.get('Status', '')}:{verified.reference or ''}"
        return await self._apply_verification(
            payment_id=payment.id,
            provider_code=provider_code,
            verified=verified,
            event_key=event_key,
            event_type="redirect_callback",
            signature_valid=True,
        )

    async def verify_webhook(
        self,
        provider_code: str,
        payload: dict[str, Any],
        raw_body: bytes,
        headers: dict[str, str],
    ) -> SettlementResult:
        payment = await self._find_payment_for_webhook(payload)
        if payment is None or payment.provider != provider_code:
            raise PaymentVerificationError("تراکنش پرداخت پیدا نشد.")
        provider = self.provider_resolver(provider_code, self.settings)
        try:
            verified = await provider.verify_webhook(payment, payload, raw_body, headers)
        except PaymentProviderError as exc:
            raise PaymentVerificationError("اعتبار امضای وب‌هوک تأیید نشد.") from exc
        event_key = f"webhook:{provider_code}:{payload.get('payment_id') or payment.provider_ref}:{payload.get('payment_status', '')}"
        return await self._apply_verification(
            payment_id=payment.id,
            provider_code=provider_code,
            verified=verified,
            event_key=event_key,
            event_type="webhook",
            signature_valid=True,
        )

    async def _apply_verification(
        self,
        *,
        payment_id: int,
        provider_code: str,
        verified: VerifiedPayment,
        event_key: str,
        event_type: str,
        signature_valid: bool,
    ) -> SettlementResult:
        safe_raw = {key: value for key, value in (verified.raw or {}).items() if key in _SAFE_RAW_KEYS}
        async with transaction(self.session):
            payment = await self.repo.get_by_id(payment_id, lock=True)
            if payment is None:
                raise PaymentVerificationError("تراکنش پرداخت پیدا نشد.")
            if payment.status == PaymentStatus.VERIFIED:
                return SettlementResult(
                    payment=payment,
                    success=True,
                    already_verified=True,
                    order_id=payment.order_id,
                )
            if payment.provider != provider_code:
                raise PaymentVerificationError("درگاه پرداخت تراکنش مطابقت ندارد.")

            if not verified.verified:
                if not await self.repo.event_exists(event_key):
                    await self.repo.add_event(
                        payment_id=payment.id,
                        provider=provider_code,
                        event_type=event_type,
                        event_key=event_key,
                        signature_valid=signature_valid,
                        processed=True,
                        payload=safe_raw,
                        created_at=utcnow(),
                        processed_at=utcnow(),
                    )
                if verified.terminal:
                    payment.status = PaymentStatus.FAILED
                    payment.admin_note = "تأیید پرداخت توسط ارائه‌دهنده انجام نشد."
                return SettlementResult(
                    payment=payment, success=False, error="پرداخت تأیید نشد.", order_id=payment.order_id
                )

            if verified.amount_toman != payment.amount:
                payment.status = PaymentStatus.FAILED
                payment.admin_note = (
                    f"مبلغ تأییدشده ({verified.amount_toman}) با مبلغ مورد انتظار ({payment.amount}) متفاوت است."
                )
                await self.repo.add_event(
                    payment_id=payment.id,
                    provider=provider_code,
                    event_type=event_type,
                    event_key=event_key + ":amount_mismatch",
                    signature_valid=signature_valid,
                    processed=True,
                    payload=safe_raw,
                    created_at=utcnow(),
                    processed_at=utcnow(),
                )
                logger.error("payment amount mismatch payment=%s", payment.id)
                return SettlementResult(
                    payment=payment,
                    success=False,
                    error="مبلغ پرداخت تأیید نشد. با پشتیبانی تماس بگیرید.",
                    order_id=payment.order_id,
                )

            await self.wallet.credit(
                payment.user_id,
                payment.amount,
                transaction_type=WalletTransactionType.DEPOSIT,
                idempotency_key=f"payment_credit:{payment.id}",
                description=f"افزایش موجودی با {provider_code}",
                reference_type="payment",
                reference_id=str(payment.id),
            )
            payment.status = PaymentStatus.VERIFIED
            payment.verified_amount = payment.amount
            payment.verified_at = utcnow()
            if verified.reference:
                payment.external_id = verified.reference[:255]
            if verified.transaction_hash:
                payment.transaction_hash = verified.transaction_hash[:255]
            payload = dict(payment.provider_payload or {})
            payload.update(safe_raw)
            payment.provider_payload = payload
            if not await self.repo.event_exists(event_key):
                await self.repo.add_event(
                    payment_id=payment.id,
                    provider=provider_code,
                    event_type=event_type,
                    event_key=event_key,
                    signature_valid=signature_valid,
                    processed=True,
                    payload=safe_raw,
                    created_at=utcnow(),
                    processed_at=utcnow(),
                )
            await self.session.flush()
            order_settled = False
            if payment.purpose == PaymentPurpose.ORDER_SETTLEMENT and payment.order_id:
                try:
                    await OrderService(self.session).pay_with_wallet(
                        payment.order_id,
                        user_id=payment.user_id,
                        method=payment.method,
                    )
                    order_settled = True
                except (StarinoError, InvalidStateError, InsufficientFundsError, NotFoundError) as exc:
                    logger.info(
                        "payment credited but order auto-settlement skipped payment=%s reason=%s",
                        payment.id,
                        type(exc).__name__,
                    )
            await self.session.flush()
            return SettlementResult(
                payment=payment,
                success=True,
                credited_amount=payment.amount,
                order_id=payment.order_id,
                order_settled=order_settled,
            )

    # ------------------------------------------------------------- admin manual
    async def approve_manual(
        self, payment_id: int, *, admin_id: int, admin_note: str | None = None
    ) -> SettlementResult:
        async with transaction(self.session):
            payment = await self.repo.get_by_id(payment_id, lock=True)
            if payment is None:
                raise NotFoundError("پرداخت پیدا نشد.")
            if payment.status == PaymentStatus.VERIFIED:
                return SettlementResult(
                    payment=payment, success=True, already_verified=True, order_id=payment.order_id
                )
            if payment.status != PaymentStatus.AWAITING_REVIEW:
                raise InvalidStateError("این پرداخت در وضعیت در انتظار بررسی نیست.")
            if payment.method != PaymentMethod.MANUAL_RIAL:
                raise InvalidStateError("این پرداخت دستی نیست.")
            await self.wallet.credit(
                payment.user_id,
                payment.amount,
                transaction_type=WalletTransactionType.DEPOSIT,
                idempotency_key=f"payment_credit:{payment.id}",
                description="تأیید پرداخت کارت‌به‌کارت",
                reference_type="payment",
                reference_id=str(payment.id),
                admin_telegram_id=None,
            )
            payment.status = PaymentStatus.VERIFIED
            payment.verified_amount = payment.amount
            payment.verified_at = utcnow()
            payment.reviewed_by_admin_id = admin_id
            payment.reviewed_at = utcnow()
            payment.admin_note = (admin_note or "")[:1000] or None
            await self.repo.add_event(
                payment_id=payment.id,
                provider="manual",
                event_type="manual_approval",
                event_key=f"manual_approve:{payment.id}",
                signature_valid=True,
                processed=True,
                payload={"admin_id": admin_id},
                created_at=utcnow(),
                processed_at=utcnow(),
            )
            await self.session.flush()
            order_settled = False
            if payment.purpose == PaymentPurpose.ORDER_SETTLEMENT and payment.order_id:
                try:
                    await OrderService(self.session).pay_with_wallet(
                        payment.order_id,
                        user_id=payment.user_id,
                        method=PaymentMethod.MANUAL_RIAL,
                    )
                    order_settled = True
                except StarinoError:
                    logger.info("manual payment credited but order settlement skipped payment=%s", payment.id)
            await self.session.flush()
            return SettlementResult(
                payment=payment,
                success=True,
                credited_amount=payment.amount,
                order_id=payment.order_id,
                order_settled=order_settled,
            )

    async def reject_manual(self, payment_id: int, *, admin_id: int, reason: str) -> SettlementResult:
        reason = (reason or "").strip()
        if len(reason) < 3:
            raise ValidationError("دلیل رد باید وارد شود.")
        async with transaction(self.session):
            payment = await self.repo.get_by_id(payment_id, lock=True)
            if payment is None:
                raise NotFoundError("پرداخت پیدا نشد.")
            if payment.status != PaymentStatus.AWAITING_REVIEW:
                raise InvalidStateError("این پرداخت در وضعیت در انتظار بررسی نیست.")
            payment.status = PaymentStatus.REJECTED
            payment.reviewed_by_admin_id = admin_id
            payment.reviewed_at = utcnow()
            payment.admin_note = reason[:1000]
            await self.repo.add_event(
                payment_id=payment.id,
                provider="manual",
                event_type="manual_rejection",
                event_key=f"manual_reject:{payment.id}",
                signature_valid=True,
                processed=True,
                payload={"admin_id": admin_id, "reason": reason[:200]},
                created_at=utcnow(),
                processed_at=utcnow(),
            )
            return SettlementResult(payment=payment, success=False, order_id=payment.order_id)

    # ---------------------------------------------------------------- TON / Stars
    async def start_ton_payment(self, user_id: int, amount: int) -> tuple[Payment, str, int]:
        from app.services.ton_payment_service import TonPaymentService

        return await TonPaymentService(self.session).start_payment(user_id, amount)

    async def start_tron_payment(self, user_id: int, amount: int) -> tuple[Payment, str, int]:
        from app.services.tron_payment_service import TronPaymentService

        return await TronPaymentService(self.session, self.settings).start_payment(user_id, amount)

    async def start_stars_payment(self, user_id: int, amount: int, order_id: int | None = None) -> tuple[Payment, int]:
        if amount <= 0:
            raise ValidationError("مبلغ باید بزرگ‌تر از صفر باشد.")
        enabled = await self.settings_service.get_bool("payment_stars_enabled", self.settings.payment_stars_enabled)
        rate = await self.settings_service.get_int("stars_toman_rate", self.settings.stars_toman_rate)
        if not enabled or rate <= 0:
            raise ConfigurationError("پرداخت Telegram Stars هنوز پیکربندی نشده است.")
        stars_amount = ceil_div(amount, rate)
        if stars_amount < 1:
            stars_amount = 1
        purpose = PaymentPurpose.ORDER_SETTLEMENT if order_id else PaymentPurpose.WALLET_TOPUP
        async with transaction(self.session):
            if order_id is not None:
                order = await self.orders.get_by_id(order_id, lock=True)
                if order is None or order.user_id != user_id:
                    raise NotFoundError("سفارش پیدا نشد.")
                if order.status != OrderStatus.AWAITING_PAYMENT:
                    raise InvalidStateError("این سفارش در وضعیت قابل پرداخت نیست.")
                amount = order.total_amount
                stars_amount = ceil_div(amount, rate)
                if stars_amount < 1:
                    stars_amount = 1
            payment = await self._create_payment_record(
                user_id=user_id,
                amount=amount,
                purpose=purpose,
                method=PaymentMethod.STARS,
                provider="telegram_stars",
                order_id=order_id,
                idempotency_key=f"stars:{uuid.uuid4().hex}",
                initial_payload={"expected_stars": stars_amount, "rate": rate},
            )
            return payment, stars_amount


    async def handle_stars_payment(self, payment_id: int, charge_id: str, stars_amount: int) -> Payment:
        async with transaction(self.session):
            payment = await self.repo.get_by_id(payment_id, lock=True)
            if payment is None or payment.method != PaymentMethod.STARS:
                raise NotFoundError("پرداخت پیدا نشد.")
            if payment.status == PaymentStatus.VERIFIED:
                return payment
            if payment.status != PaymentStatus.PENDING:
                raise InvalidStateError("این پرداخت در وضعیت قابل تأیید نیست.")
            expected_stars = int((payment.provider_payload or {}).get("expected_stars", 0))
            if expected_stars > 0 and stars_amount != expected_stars:
                payment.status = PaymentStatus.FAILED
                payment.admin_note = f"مبلغ Stars ({stars_amount}) با مقدار مورد انتظار ({expected_stars}) متفاوت است."
                raise PaymentVerificationError("مبلغ پرداخت Stars تأیید نشد.")
            # duplicate charge check
            existing = await self.repo.get_by_provider_ref("telegram_stars", charge_id)
            if existing is not None and existing.id != payment.id:
                raise DuplicateOperationError("این پرداخت قبلاً ثبت شده است.")
            if payment.purpose == PaymentPurpose.WALLET_TOPUP:
                await self.wallet.credit(
                    payment.user_id,
                    payment.amount,
                    transaction_type=WalletTransactionType.DEPOSIT,
                    idempotency_key=f"stars_credit:{payment.id}",
                    description="پرداخت Telegram Stars",
                    reference_type="payment",
                    reference_id=str(payment.id),
                )
            else:
                from app.services.order_service import OrderService

                await OrderService(self.session).mark_paid(
                    payment.order_id,
                    user_id=payment.user_id,
                    method=PaymentMethod.STARS,
                    payment_id=payment.id,
                )
            payment.status = PaymentStatus.VERIFIED
            payment.verified_amount = payment.amount
            payment.verified_at = utcnow()
            payment.transaction_hash = charge_id
            payment.provider_ref = charge_id
            payload = dict(payment.provider_payload or {})
            payload["telegram_payment_charge_id"] = charge_id
            payment.provider_payload = payload
            await self.session.flush()
            return payment

    # ------------------------------------------------------------------ queries
    async def pending_manual(self, limit: int = 20) -> list[Payment]:
        async with transaction(self.session):
            return await self.repo.awaiting_review(limit)

    async def pending_manual_count(self) -> int:
        async with transaction(self.session):
            return await self.repo.awaiting_review_count()

    async def recent_for_user(self, user_id: int, limit: int = 10) -> list[Payment]:
        async with transaction(self.session):
            return await self.repo.user_payments(user_id, limit)

    async def get_for_user(self, payment_id: int, user_id: int) -> Payment:
        async with transaction(self.session):
            payment = await self.repo.get_by_id(payment_id)
            if payment is None or payment.user_id != user_id:
                raise NotFoundError("پرداخت پیدا نشد.")
            return payment

    async def get_for_admin(self, payment_id: int) -> Payment:
        async with transaction(self.session):
            payment = await self.repo.get_by_id(payment_id)
            if payment is None:
                raise NotFoundError("پرداخت پیدا نشد.")
            return payment

    async def expire_due(self, limit: int = 100) -> list[Payment]:
        async with transaction(self.session):
            payments = await self.repo.due_to_expire(utcnow(), limit=limit)
            for payment in payments:
                payment.status = PaymentStatus.EXPIRED
            return payments
