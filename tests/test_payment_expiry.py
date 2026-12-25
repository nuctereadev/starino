import pytest
from datetime import datetime, timedelta, timezone

from app.core.enums import PaymentStatus
from app.models import TonMonitoredTransaction, TronMonitoredTransaction
from app.services.ton_payment_service import TonPaymentService
from app.services.tron_payment_service import TronPaymentService
from app.services.user_service import UserService
from app.services.wallet_service import WalletService


@pytest.mark.asyncio
async def test_ton_expired_payment_not_credited(session, settings):
    settings.ton_destination_address = "EQdest"
    settings.ton_toman_rate = 1000
    from app.services.settings_service import SettingsService

    await SettingsService(session).set("payment_ton_enabled", "true")
    await SettingsService(session).set("ton_toman_rate", "1000")

    users = UserService(session)
    user = (await users.register(telegram_id=93, first_name="E", last_name=None, username="e", language_code=None)).user
    svc = TonPaymentService(session, settings)
    payment, _, expected = await svc.start_payment(user.id, 1000)
    # force expiry in the past
    payment.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=5)
    await session.flush()

    record = TonMonitoredTransaction(
        network="mainnet",
        transaction_hash="late-ton",
        logical_time=999,
        source_address="EQsrc",
        destination_address="EQdest",
        amount_nanotons=expected,
        comment=payment.provider_payload["comment"],
        transaction_timestamp=datetime.now(timezone.utc).replace(tzinfo=None),  # sent after expiry
        status="finalized",
    )
    session.add(record)
    await session.flush()

    processed = await TonPaymentService(session, settings).process_finalized_payments()
    assert processed == 0
    refreshed = await svc.payments.get_by_id(payment.id)
    assert refreshed.status == PaymentStatus.EXPIRED
    wallet = await WalletService(session).get(user.id)
    assert wallet.main_balance == 0


@pytest.mark.asyncio
async def test_tron_expired_payment_not_credited(session, settings):
    settings.tron_destination_address = "Tdest"
    settings.tron_toman_rate = 1000
    settings.tron_asset = "TRX"
    from app.services.settings_service import SettingsService

    await SettingsService(session).set("payment_tron_enabled", "true")
    await SettingsService(session).set("tron_toman_rate", "1000")
    await SettingsService(session).set("tron_asset", "TRX")
    await SettingsService(session).set("tron_destination_address", "Tdest")

    users = UserService(session)
    user = (await users.register(telegram_id=94, first_name="E2", last_name=None, username="e2", language_code=None)).user
    svc = TronPaymentService(session, settings)
    payment, _, expected = await svc.start_payment(user.id, 1000)
    payment.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=5)
    await session.flush()

    record = TronMonitoredTransaction(
        network="mainnet",
        asset="TRX",
        txid="latetron",
        block_number=100,
        source_address="Tsrc",
        destination_address="Tdest",
        amount_base=expected,
        decimals=6,
        transaction_timestamp=datetime.now(timezone.utc).replace(tzinfo=None),
        status="finalized",
    )
    session.add(record)
    await session.flush()

    processed = await TronPaymentService(session, settings).process_finalized_payments()
    assert processed == 0
    refreshed = await svc.payments.get_by_id(payment.id)
    assert refreshed.status == PaymentStatus.EXPIRED
    wallet = await WalletService(session).get(user.id)
    assert wallet.main_balance == 0