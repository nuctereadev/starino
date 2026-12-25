import pytest
from datetime import datetime, timezone

from app.core.enums import PaymentMethod, PaymentStatus
from app.models import TonMonitoredTransaction
from app.services.payment_service import PaymentService
from app.services.ton_payment_service import TonPaymentService
from app.services.user_service import UserService
from app.services.wallet_service import WalletService


@pytest.mark.asyncio
async def test_ton_payment_credits_after_finalized(session, settings):
    settings.ton_destination_address = "EQdest"
    settings.ton_toman_rate = 1000  # 1000 Toman per TON
    from app.services.settings_service import SettingsService

    await SettingsService(session).set("payment_ton_enabled", "true")
    await SettingsService(session).set("ton_toman_rate", "1000")

    users = UserService(session)
    user = (await users.register(telegram_id=90, first_name="T", last_name=None, username="t", language_code=None)).user

    svc = TonPaymentService(session, settings)
    payment, instructions, expected_nanotons = await svc.start_payment(user.id, 2000)
    assert payment.method == PaymentMethod.TON
    assert payment.status == PaymentStatus.PENDING

    # Create finalized matching transaction
    record = TonMonitoredTransaction(
        network="mainnet",
        transaction_hash="tonpayhash",
        logical_time=500,
        source_address="EQsource",
        destination_address="EQdest",
        amount_nanotons=expected_nanotons,
        comment=payment.provider_payload["comment"],
        transaction_timestamp=datetime.now(timezone.utc),
        status="finalized",
    )
    session.add(record)
    await session.flush()

    processed = await TonPaymentService(session, settings).process_finalized_payments()
    assert processed == 1
    refreshed = await PaymentService(session, settings).get_for_admin(payment.id)
    assert refreshed.status == PaymentStatus.VERIFIED
    wallet = await WalletService(session).get(user.id)
    assert wallet.main_balance == 2000

    # Duplicate processing does not double credit
    await TonPaymentService(session, settings).process_finalized_payments()
    wallet2 = await WalletService(session).get(user.id)
    assert wallet2.main_balance == 2000


@pytest.mark.asyncio
async def test_stars_payment_handle(session, settings):
    settings.stars_toman_rate = 1000
    from app.services.settings_service import SettingsService

    await SettingsService(session).set("payment_stars_enabled", "true")
    await SettingsService(session).set("stars_toman_rate", "1000")

    users = UserService(session)
    user = (await users.register(telegram_id=91, first_name="S", last_name=None, username="s", language_code=None)).user

    payments = PaymentService(session, settings)
    payment, stars_amount = await payments.start_stars_payment(user.id, 3000)
    assert payment.method == PaymentMethod.STARS

    result = await payments.handle_stars_payment(payment.id, "charge-1", stars_amount)
    assert result.status == PaymentStatus.VERIFIED
    wallet = await WalletService(session).get(user.id)
    assert wallet.main_balance == 3000

    # duplicate charge returns same payment without double credit
    result2 = await payments.handle_stars_payment(payment.id, "charge-1", stars_amount)
    assert result2.status == PaymentStatus.VERIFIED
    wallet2 = await WalletService(session).get(user.id)
    assert wallet2.main_balance == 3000