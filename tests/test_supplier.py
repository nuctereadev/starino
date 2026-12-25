import pytest

from app.core.enums import OrderStatus
from app.integrations.suppliers.base import SupplierAdapter, SupplierError, SupplierOrderRequest, SupplierState, SupplierSubmitResult
from app.repositories.catalog_repository import CatalogRepository
from app.services.delivery_service import DeliveryService
from app.services.order_service import OrderService
from app.services.user_service import UserService
from app.services.wallet_service import WalletService


class FailingSupplier(SupplierAdapter):
    async def submit(self, request: SupplierOrderRequest):
        raise SupplierError("boom")

    async def get_status(self, external_id, request):
        return SupplierSubmitResult(accepted=False, state=SupplierState.FAILED)


class ManualOnlySupplier(SupplierAdapter):
    async def submit(self, request):
        return SupplierSubmitResult(accepted=False, state=SupplierState.MANUAL, message="manual")

    async def get_status(self, external_id, request):
        return SupplierSubmitResult(accepted=False, state=SupplierState.MANUAL)


async def _product(session, supplier_id=None, delivery_mode="auto"):
    cats = await CatalogRepository(session).categories(active_only=True)
    return await CatalogRepository(session).create_product(
        category_id=cats[0].id, name_fa="P", price=1000, cost_price=400,
        min_quantity=1, max_quantity=5, destination_kind="telegram_username",
        destination_label_fa="user", delivery_mode=delivery_mode, is_active=True,
        supplier_id=supplier_id,
    )


@pytest.mark.asyncio
async def test_supplier_failure_marks_manual(session, settings):
    users = UserService(session)
    user = (await users.register(telegram_id=60, first_name="S", last_name=None, username="s", language_code=None)).user
    await WalletService(session).credit(
        user.id, 10000,
        transaction_type=__import__("app.core.enums", fromlist=["WalletTransactionType"]).WalletTransactionType.DEPOSIT,
        idempotency_key="dep-s", description="deposit",
    )
    product = await _product(session, delivery_mode="auto")
    # attach a supplier row
    from app.repositories.catalog_repository import CatalogRepository
    supplier = await CatalogRepository(session).create_supplier(code="fail", name="Fail", adapter_type="http_json", is_active=True)
    product.supplier_id = supplier.id
    await session.flush()

    orders = OrderService(session)
    order = await orders.create_order(user_id=user.id, product_id=product.id, quantity=1, destination="validuser", expected_total=1000)
    await orders.pay_with_wallet(order.id, user_id=user.id)

    delivery = DeliveryService(session, settings, adapter_resolver=lambda s, st: FailingSupplier())
    outcome = await delivery.submit(order.id)
    assert outcome.state == SupplierState.MANUAL
    refreshed = await orders.get_for_user(order.id, user.id)
    assert refreshed.status == OrderStatus.MANUAL_PENDING
    assert refreshed.delivery_status.value == "manual_pending"
    # Not completed
    assert refreshed.status != OrderStatus.COMPLETED


@pytest.mark.asyncio
async def test_no_supplier_marks_manual(session, settings):
    users = UserService(session)
    user = (await users.register(telegram_id=61, first_name="S2", last_name=None, username="s2", language_code=None)).user
    await WalletService(session).credit(
        user.id, 10000,
        transaction_type=__import__("app.core.enums", fromlist=["WalletTransactionType"]).WalletTransactionType.DEPOSIT,
        idempotency_key="dep-s2", description="deposit",
    )
    product = await _product(session, delivery_mode="manual")
    orders = OrderService(session)
    order = await orders.create_order(user_id=user.id, product_id=product.id, quantity=1, destination="validuser", expected_total=1000)
    await orders.pay_with_wallet(order.id, user_id=user.id)
    delivery = DeliveryService(session, settings)
    outcome = await delivery.submit(order.id)
    assert outcome.state == SupplierState.MANUAL




