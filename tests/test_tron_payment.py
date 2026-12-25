import pytest
from datetime import datetime, timezone

from app.core.enums import PaymentMethod, PaymentStatus
from app.models import TronMonitoredTransaction
from app.services.payment_service import PaymentService
from app.services.tron_payment_service import TronPaymentService
from app.services.user_service import UserService
from app.services.wallet_service import WalletService


@pytest.mark.asyncio
async def test_tron_payment_credits_after_finalized(session, settings):
    settings.tron_destination_address = "Tdest"
    settings.tron_toman_rate = 1000
    settings.tron_asset = "TRX"
    from app.services.settings_service import SettingsService

    await SettingsService(session).set("payment_tron_enabled", "true")
    await SettingsService(session).set("tron_toman_rate", "1000")
    await SettingsService(session).set("tron_asset", "TRX")
    await SettingsService(session).set("tron_destination_address", "Tdest")

    users = UserService(session)
    user = (await users.register(telegram_id=92, first_name="Tr", last_name=None, username="tr", language_code=None)).user

    svc = TronPaymentService(session, settings)
    payment, instructions, expected_base = await svc.start_payment(user.id, 2000)
    assert payment.method == PaymentMethod.TRON
    assert payment.status == PaymentStatus.PENDING

    record = TronMonitoredTransaction(
        network="mainnet",
        asset="TRX",
        txid="tronpayhash",
        block_number=100,
        source_address="Tsource",
        destination_address="Tdest",
        amount_base=expected_base,
        decimals=6,
        transaction_timestamp=datetime.now(timezone.utc),
        status="finalized",
    )
    session.add(record)
    await session.flush()

    processed = await TronPaymentService(session, settings).process_finalized_payments()
    assert processed == 1
    refreshed = await PaymentService(session, settings).get_for_admin(payment.id)
    assert refreshed.status == PaymentStatus.VERIFIED
    wallet = await WalletService(session).get(user.id)
    assert wallet.main_balance == 2000

    await TronPaymentService(session, settings).process_finalized_payments()
    wallet2 = await WalletService(session).get(user.id)
    assert wallet2.main_balance == 2000