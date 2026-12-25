import pytest

from app.core.enums import PaymentMethod, ProductType
from app.services.payment_eligibility_service import PaymentEligibilityService


def test_digital_telegram_only_stars():
    available = {
        PaymentMethod.WALLET: True,
        PaymentMethod.STARS: True,
        PaymentMethod.TON: True,
        PaymentMethod.MANUAL_RIAL: True,
    }
    allowed = PaymentEligibilityService.allowed_methods(ProductType.DIGITAL, "telegram_bot", available)
    assert allowed == {PaymentMethod.STARS}
    assert PaymentEligibilityService.is_allowed(ProductType.DIGITAL, "telegram_bot", PaymentMethod.WALLET, available) is False


def test_non_digital_allows_configured():
    available = {PaymentMethod.WALLET: True, PaymentMethod.STARS: True}
    allowed = PaymentEligibilityService.allowed_methods(ProductType.PHYSICAL, "telegram_bot", available)
    assert allowed == {PaymentMethod.WALLET, PaymentMethod.STARS}