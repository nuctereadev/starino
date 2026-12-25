import uuid
from decimal import Decimal

import pytest

from app.core.enums import PaymentMethod, PaymentStatus
from app.integrations.payments.base import PaymentProvider, PaymentInitiation, VerifiedPayment
from app.services.payment_service import PaymentService
from app.services.user_service import UserService


class FakeProvider(PaymentProvider):
    code = "zarinpal"

    def __init__(self):
        self.verified = False

    async def create(self, payment, context):
        return PaymentInitiation(provider_ref=f"AUTH-{payment.id}", payment_url="https://example.com/pay")

    async def verify_redirect(self, payment, payload):
        self.verified = True
        return VerifiedPayment(verified=True, amount_toman=payment.amount, provider_ref=payment.provider_ref, reference="REF1", terminal=False)


@pytest.mark.asyncio
async def test_payment_verification_and_duplicate(session, settings, monkeypatch):
    users = UserService(session)
    user = (await users.register(telegram_id=5, first_name="P", last_name=None, username="p", language_code=None)).user

    settings.payment_zarinpal_enabled = True
    settings.payment_zarinpal_merchant_id = "test-merchant"
    settings.public_base_url = "https://example.com"
    from app.services.settings_service import SettingsService
    await SettingsService(session).set("min_topup", "1000")
    provider = FakeProvider()

    payments = PaymentService(session, settings, provider_resolver=lambda code, s: provider)
    start = await payments.start_online(user_id=user.id, method=PaymentMethod.ONLINE_GATEWAY, amount=5000)
    payment = start.payment
    assert payment.status == PaymentStatus.PENDING
    assert payment.payment_url

    # Verify first callback
    result1 = await payments.verify_redirect("zarinpal", {"Authority": payment.provider_ref, "Status": "OK"})
    assert result1.success is True
    assert result1.credited_amount == 5000
    assert result1.already_verified is False

    # Duplicate callback does not double credit
    result2 = await payments.verify_redirect("zarinpal", {"Authority": payment.provider_ref, "Status": "OK"})
    assert result2.success is True
    assert result2.already_verified is True

    wallet = await __import__("app.services.wallet_service", fromlist=["WalletService"]).WalletService(session).get(user.id)
    assert wallet.main_balance == 5000


@pytest.mark.asyncio
async def test_payment_amount_mismatch_does_not_credit(session, settings, monkeypatch):
    users = UserService(session)
    user = (await users.register(telegram_id=6, first_name="P2", last_name=None, username="p2", language_code=None)).user

    class MismatchProvider(PaymentProvider):
        code = "zarinpal"
        async def create(self, payment, context):
            return PaymentInitiation(provider_ref=f"AUTH-{payment.id}", payment_url="https://example.com/pay")
        async def verify_redirect(self, payment, payload):
            return VerifiedPayment(verified=True, amount_toman=payment.amount + 1, provider_ref=payment.provider_ref, terminal=True)

    settings.payment_zarinpal_enabled = True
    settings.payment_zarinpal_merchant_id = "test-merchant"
    settings.public_base_url = "https://example.com"
    from app.services.settings_service import SettingsService
    await SettingsService(session).set("min_topup", "1000")
    provider = MismatchProvider()
    payments = PaymentService(session, settings, provider_resolver=lambda code, s: provider)
    start = await payments.start_online(user_id=user.id, method=PaymentMethod.ONLINE_GATEWAY, amount=1000)
    result = await payments.verify_redirect("zarinpal", {"Authority": start.payment.provider_ref, "Status": "OK"})
    assert result.success is False
    wallet = await __import__("app.services.wallet_service", fromlist=["WalletService"]).WalletService(session).get(user.id)
    assert wallet.main_balance == 0




