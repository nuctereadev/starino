import pytest

from app.repositories.catalog_repository import CatalogRepository
from app.services.order_service import OrderService
from app.services.referral_service import ReferralService
from app.services.user_service import UserService
from app.services.wallet_service import WalletService


async def _product(session):
    cats = await CatalogRepository(session).categories(active_only=True)
    return await CatalogRepository(session).create_product(
        category_id=cats[0].id, name_fa="P", price=1000, cost_price=400,
        min_quantity=1, max_quantity=5, destination_kind="telegram_username",
        destination_label_fa="user", delivery_mode="manual", is_active=True,
    )


@pytest.mark.asyncio
async def test_referral_commission_accrual_and_claim(session):
    users = UserService(session)
    referrer = (await users.register(telegram_id=10, first_name="Ref", last_name=None, username="ref", language_code=None)).user
    invited = (await users.register(telegram_id=11, first_name="Inv", last_name=None, username="inv", language_code=None, start_param=f"ref_{referrer.telegram_id}")).user
    product = await _product(session)
    from app.services.settings_service import SettingsService
    await SettingsService(session).set("referral_hold_hours", "0")
    await WalletService(session).credit(
        invited.id, 10000,
        transaction_type=__import__("app.core.enums", fromlist=["WalletTransactionType"]).WalletTransactionType.DEPOSIT,
        idempotency_key="dep-ref", description="deposit",
    )
    orders = OrderService(session)
    order = await orders.create_order(user_id=invited.id, product_id=product.id, quantity=1, destination="validuser", expected_total=1000)
    await orders.pay_with_wallet(order.id, user_id=invited.id)
    await orders.complete_order(order.id)
    # commission base = 1000 - 400 = 600, 5% = 30
    stats = await ReferralService(session).stats(referrer.id)
    assert stats.commission_accrued >= 30
    assert stats.points >= 0
    result = await ReferralService(session).claim(referrer.id)
    assert result.amount >= 30
    wallet = await WalletService(session).get(referrer.id)
    assert wallet.main_balance >= 30


@pytest.mark.asyncio
async def test_referral_reversal_on_refund(session):
    users = UserService(session)
    referrer = (await users.register(telegram_id=20, first_name="Ref2", last_name=None, username="ref2", language_code=None)).user
    invited = (await users.register(telegram_id=21, first_name="Inv2", last_name=None, username="inv2", language_code=None, start_param=f"ref_{referrer.telegram_id}")).user
    product = await _product(session)
    await WalletService(session).credit(
        invited.id, 10000,
        transaction_type=__import__("app.core.enums", fromlist=["WalletTransactionType"]).WalletTransactionType.DEPOSIT,
        idempotency_key="dep-ref2", description="deposit",
    )
    orders = OrderService(session)
    order = await orders.create_order(user_id=invited.id, product_id=product.id, quantity=1, destination="validuser", expected_total=1000)
    await orders.pay_with_wallet(order.id, user_id=invited.id)
    await orders.complete_order(order.id)
    await ReferralService(session).claim(referrer.id)
    balance_before = (await WalletService(session).get(referrer.id)).main_balance
    await orders.refund_order(order.id, admin_id=999, reason="refund")
    balance_after = (await WalletService(session).get(referrer.id)).main_balance
    assert balance_after <= balance_before
    # commission reversed
    commissions = await ReferralService(session).my_commissions(referrer.id, limit=20)
    assert any(c.status.value == "reversed" for c in commissions)




