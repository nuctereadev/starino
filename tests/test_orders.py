import pytest

from app.core.enums import OrderStatus
from app.repositories.catalog_repository import CatalogRepository
from app.services.order_service import OrderService
from app.services.user_service import UserService
from app.services.wallet_service import WalletService


async def _product(session):
    cats = await CatalogRepository(session).categories(active_only=True)
    cat = cats[0]
    return await CatalogRepository(session).create_product(
        category_id=cat.id,
        name_fa="استارز 100",
        price=1000,
        cost_price=600,
        min_quantity=1,
        max_quantity=5,
        destination_kind="telegram_username",
        destination_label_fa="نام کاربری",
        delivery_mode="manual",
        is_active=True,
    )


@pytest.mark.asyncio
async def test_order_creation_payment_and_cancellation(session):
    users = UserService(session)
    user = (await users.register(telegram_id=1, first_name="Buyer", last_name=None, username="buyer", language_code=None)).user
    product = await _product(session)
    await WalletService(session).credit(
        user.id, 5000,
        transaction_type=__import__("app.core.enums", fromlist=["WalletTransactionType"]).WalletTransactionType.DEPOSIT,
        idempotency_key="dep-order",
        description="deposit",
    )

    orders = OrderService(session)
    order = await orders.create_order(
        user_id=user.id,
        product_id=product.id,
        quantity=2,
        destination="validuser",
        expected_total=2000,
    )
    order_id = order.id
    user_id = user.id
    assert order.status == OrderStatus.AWAITING_PAYMENT
    assert order.total_amount == 2000

    # Pay from wallet
    paid = await orders.pay_with_wallet(order_id, user_id=user_id)
    assert paid.status == OrderStatus.PAID

    # Cancel paid order is not allowed for users
    with pytest.raises(Exception):
        await orders.cancel_unpaid(order_id, user_id=user_id)

    # Refund by admin releases money
    await orders.refund_order(order_id, admin_id=999, reason="test refund")
    refreshed = await orders.get_for_user(order_id, user_id)
    assert refreshed.status == OrderStatus.REFUNDED
    wallet = await WalletService(session).get(user_id)
    assert wallet.main_balance == 5000  # 5000 - 2000 + 2000


@pytest.mark.asyncio
async def test_order_cancellation_releases_store_credit(session):
    users = UserService(session)
    user = (await users.register(telegram_id=2, first_name="Buyer2", last_name=None, username="buyer2", language_code=None)).user
    user_id = user.id
    product = await _product(session)
    wallet = WalletService(session)
    await wallet.discount_credit(
        user_id, 500,
        idempotency_key="dc-1",
        description="discount credit",
    )
    orders = OrderService(session)
    order = await orders.create_order(
        user_id=user_id,
        product_id=product.id,
        quantity=1,
        destination="validuser",
        use_store_credit=True,
        expected_total=500,
    )
    order_id = order.id
    assert order.store_credit_amount == 500
    await orders.cancel_unpaid(order_id, user_id=user_id, reason="cancel")
    wallet2 = await wallet.get(user_id)
    assert wallet2.discount_balance == 500


@pytest.mark.asyncio
async def test_order_tracking_access_control(session):
    users = UserService(session)
    user1 = (await users.register(telegram_id=3, first_name="A", last_name=None, username="a", language_code=None)).user
    user2 = (await users.register(telegram_id=4, first_name="B", last_name=None, username="b", language_code=None)).user
    u1 = user1.id
    u2 = user2.id
    product = await _product(session)
    order = await OrderService(session).create_order(
        user_id=u1, product_id=product.id, quantity=1, destination="validuser", expected_total=1000
    )
    oid = order.id
    code = order.tracking_code
    # user2 cannot track
    with pytest.raises(Exception):
        await OrderService(session).track(u2, code)
    # user1 can
    found = await OrderService(session).track(u1, code)
    assert found.id == oid




