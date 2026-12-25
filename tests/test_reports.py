import pytest
from types import SimpleNamespace

from app.models import ReportLog
from app.repositories.catalog_repository import CatalogRepository
from app.services.order_service import OrderService
from app.services.user_service import UserService
from app.services.wallet_service import WalletService
from app.services.reporting_service import GroupReportingService


class FakeBot:
    def __init__(self, fail=False):
        self.fail = fail
        self.sent = []

    async def send_message(self, chat_id, text, parse_mode=None):
        if self.fail:
            raise RuntimeError("send failed")
        msg = SimpleNamespace(message_id=123)
        self.sent.append((chat_id, text))
        return msg


async def _product(session):
    cats = await CatalogRepository(session).categories(active_only=True)
    if not cats:
        await CatalogRepository(session).create_category(slug="telegram_stars", title_fa="S", is_active=True, sort_order=1)
        cats = await CatalogRepository(session).categories(active_only=True)
    return await CatalogRepository(session).create_product(
        category_id=cats[0].id, name_fa="P", price=1000, cost_price=400,
        min_quantity=1, max_quantity=5, destination_kind="telegram_username",
        destination_label_fa="user", delivery_mode="manual", is_active=True,
    )


@pytest.mark.asyncio
async def test_purchase_report_enqueue_and_process(session, settings):
    settings.report_chat_id = "12345"
    settings.purchase_report_enabled = True
    from app.services.settings_service import SettingsService

    await SettingsService(session).set("report_chat_id", "12345")
    await SettingsService(session).set("purchase_report_enabled", "true")

    users = UserService(session)
    user = (await users.register(telegram_id=80, first_name="R", last_name=None, username="r", language_code=None)).user
    product = await _product(session)
    await WalletService(session).credit(
        user.id, 10000,
        transaction_type=__import__("app.core.enums", fromlist=["WalletTransactionType"]).WalletTransactionType.DEPOSIT,
        idempotency_key="dep-report", description="deposit",
    )
    orders = OrderService(session)
    order = await orders.create_order(user_id=user.id, product_id=product.id, quantity=1, destination="validuser", expected_total=1000)
    await orders.pay_with_wallet(order.id, user_id=user.id)
    await orders.complete_order(order.id)

    # Duplicate enqueue returns same log
    first = await GroupReportingService(session).enqueue_purchase_report(order)
    second = await GroupReportingService(session).enqueue_purchase_report(order)
    assert first.id == second.id

    bot = FakeBot()
    sent = await GroupReportingService(session).process_pending(bot)
    assert sent == 1
    assert len(bot.sent) == 1

    from sqlalchemy import select

    log = (await session.execute(select(ReportLog).where(ReportLog.id == first.id))).scalar_one()
    assert log.status == "sent"
    assert log.message_id == 123


@pytest.mark.asyncio
async def test_report_delivery_failure_retry(session, settings):
    settings.report_chat_id = "12345"
    settings.purchase_report_enabled = True
    from app.services.settings_service import SettingsService

    await SettingsService(session).set("report_chat_id", "12345")
    await SettingsService(session).set("purchase_report_enabled", "true")

    users = UserService(session)
    user = (await users.register(telegram_id=81, first_name="R2", last_name=None, username="r2", language_code=None)).user
    product = await _product(session)
    await WalletService(session).credit(
        user.id, 10000,
        transaction_type=__import__("app.core.enums", fromlist=["WalletTransactionType"]).WalletTransactionType.DEPOSIT,
        idempotency_key="dep-report2", description="deposit",
    )
    orders = OrderService(session)
    order = await orders.create_order(user_id=user.id, product_id=product.id, quantity=1, destination="validuser", expected_total=1000)
    await orders.pay_with_wallet(order.id, user_id=user.id)
    await orders.complete_order(order.id)
    log = await GroupReportingService(session).enqueue_purchase_report(order)

    bot = FakeBot(fail=True)
    sent = await GroupReportingService(session).process_pending(bot)
    assert sent == 0
    from sqlalchemy import select

    refreshed = (await session.execute(select(ReportLog).where(ReportLog.id == log.id))).scalar_one()
    assert refreshed.status == "failed"