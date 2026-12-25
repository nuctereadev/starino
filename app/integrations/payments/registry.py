from __future__ import annotations

from app.config import Settings
from app.core.exceptions import ConfigurationError
from app.integrations.payments.base import PaymentProvider
from app.integrations.payments.nowpayments import NowPaymentsProvider
from app.integrations.payments.zarinpal import ZarinpalProvider


def get_payment_provider(code: str, settings: Settings) -> PaymentProvider:
    if code == "zarinpal":
        if not settings.payment_zarinpal_enabled:
            raise ConfigurationError("درگاه زرین‌پال فعال نیست.")
        return ZarinpalProvider(settings)
    if code == "nowpayments":
        if not settings.payment_crypto_enabled:
            raise ConfigurationError("پرداخت رمزارزی فعال نیست.")
        return NowPaymentsProvider(settings)
    raise ConfigurationError("درگاه پرداخت پشتیبانی نمی‌شود.")
