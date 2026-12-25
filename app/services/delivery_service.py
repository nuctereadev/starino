from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.database import transaction
from app.core.enums import DeliveryStatus, OrderStatus
from app.core.exceptions import ConfigurationError, NotFoundError, StarinoError
from app.integrations.suppliers.base import (
    SupplierAdapter,
    SupplierError,
    SupplierOrderRequest,
    SupplierState,
    SupplierSubmitResult,
    SupplierTimeoutError,
)
from app.integrations.suppliers.manual import ManualSupplierAdapter
from app.integrations.suppliers.registry import get_supplier_adapter
from app.models import Order, Supplier
from app.repositories.catalog_repository import CatalogRepository
from app.repositories.order_repository import OrderRepository
from app.services.order_service import OrderService
from app.services.settings_service import SettingsService

logger = logging.getLogger(__name__)

AdapterResolver = Callable[[Supplier | None, Settings], SupplierAdapter]


@dataclass
class DeliveryOutcome:
    order_id: int
    state: SupplierState
    completed: bool = False
    message: str | None = None
    external_id: str | None = None


class DeliveryService:
    """Coordinates supplier delivery. It never marks delivery successful on failure."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        *,
        adapter_resolver: AdapterResolver | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.orders = OrderRepository(session)
        self.catalog = CatalogRepository(session)
        self.settings_service = SettingsService(session)
        self.adapter_resolver = adapter_resolver or get_supplier_adapter

    def _request_for(self, order: Order) -> SupplierOrderRequest:
        item = order.items[0] if order.items else None
        if item is None:
            raise SupplierError("Order has no item")
        return SupplierOrderRequest(
            order_number=order.order_number,
            product_code=(item.extra or {}).get("external_code"),
            product_name=item.product_name,
            quantity=item.quantity,
            destination=order.destination,
            destination_note=order.destination_note,
            amount_toman=order.total_amount,
            idempotency_key=order.delivery_idempotency_key,
        )

    async def _mark_manual(self, order_id: int, message: str) -> DeliveryOutcome:
        async with transaction(self.session):
            order = await self.orders.get_by_id(order_id, lock=True)
            if order is None:
                raise NotFoundError("سفارش پیدا نشد.")
            if order.status in {OrderStatus.COMPLETED, OrderStatus.REFUNDED, OrderStatus.CANCELLED}:
                return DeliveryOutcome(
                    order_id=order.id,
                    state=SupplierState.DELIVERED if order.status == OrderStatus.COMPLETED else SupplierState.FAILED,
                    message="order is terminal",
                )
            order.status = OrderStatus.MANUAL_PENDING
            order.delivery_status = DeliveryStatus.MANUAL_PENDING
            order.delivery_error = message[:1000]
            await self.orders.add_history(
                order.id,
                OrderStatus.MANUAL_PENDING,
                note=f"پردازش دستی لازم است: {message[:300]}",
                actor_type="system",
            )
            await self.session.flush()
            return DeliveryOutcome(
                order_id=order.id, state=SupplierState.MANUAL, message=message, external_id=order.external_order_id
            )

    async def submit(self, order_id: int) -> DeliveryOutcome:
        supplier: Supplier | None = None
        adapter: SupplierAdapter = ManualSupplierAdapter()
        request: SupplierOrderRequest | None = None
        async with transaction(self.session):
            order = await self.orders.get_by_id(order_id, lock=True)
            if order is None:
                raise NotFoundError("سفارش پیدا نشد.")
            if order.status in {OrderStatus.COMPLETED}:
                return DeliveryOutcome(
                    order_id=order.id,
                    state=SupplierState.DELIVERED,
                    completed=True,
                    external_id=order.external_order_id,
                )
            if order.status in {OrderStatus.CANCELLED, OrderStatus.REFUNDED}:
                return DeliveryOutcome(
                    order_id=order.id, state=SupplierState.FAILED, message="order is not deliverable"
                )
            if order.delivery_status in {
                DeliveryStatus.SUBMITTED,
                DeliveryStatus.DELIVERED,
                DeliveryStatus.PROCESSING,
                DeliveryStatus.MANUAL_PENDING,
            }:
                return DeliveryOutcome(
                    order_id=order.id,
                    state=SupplierState.PENDING
                    if order.delivery_status in {DeliveryStatus.SUBMITTED, DeliveryStatus.PROCESSING}
                    else SupplierState.MANUAL
                    if order.delivery_status == DeliveryStatus.MANUAL_PENDING
                    else SupplierState.DELIVERED,
                    completed=order.status == OrderStatus.COMPLETED,
                    external_id=order.external_order_id,
                )
            if order.status not in {OrderStatus.PAID, OrderStatus.PROCESSING}:
                raise StarinoError("سفارش برای ارسال به تأمین‌کننده آماده نیست.")
            if len(order.items) != 1:
                return await self._mark_manual(order.id, "Multi-item automatic delivery is not configured")
            if order.supplier_id:
                supplier = await self.catalog.get_supplier(order.supplier_id)
            from app.utils.enums import enum_value

            if enum_value(order.delivery_mode) == "manual" or supplier is None:
                return await self._mark_manual(order.id, "No automated supplier configured")
            try:
                adapter = self.adapter_resolver(supplier, self.settings)
            except (ConfigurationError, StarinoError) as exc:
                return await self._mark_manual(order.id, str(exc))
            if isinstance(adapter, ManualSupplierAdapter):
                return await self._mark_manual(order.id, "Supplier adapter is manual")
            try:
                request = self._request_for(order)
            except SupplierError as exc:
                return await self._mark_manual(order.id, str(exc))
            order.delivery_status = DeliveryStatus.PROCESSING
            order.status = OrderStatus.PROCESSING
            order.delivery_attempts += 1
            order.delivery_error = None
            await self.orders.add_history(
                order.id,
                OrderStatus.PROCESSING,
                note="سفارش برای تحویل خودکار به تأمین‌کننده ارسال شد.",
                actor_type="system",
            )
            await self.session.flush()

        assert request is not None
        try:
            result = await adapter.submit(request)
        except SupplierTimeoutError:
            logger.warning("supplier submission timeout order=%s", order_id)
            return await self._mark_manual(
                order_id,
                "زمان پاسخ تأمین‌کننده به پایان رسید؛ وضعیت سفارش باید به‌صورت دستی بررسی شود.",
            )
        except SupplierError as exc:
            logger.warning("supplier submission failed order=%s type=%s", order_id, type(exc).__name__)
            return await self._mark_manual(order_id, f"خطای تأمین‌کننده: {exc}")
        except Exception:
            logger.exception("unexpected supplier submission error order=%s", order_id)
            return await self._mark_manual(order_id, "خطای پیش‌بینی‌نشده در ارتباط با تأمین‌کننده.")

        return await self._apply_submit_result(order_id, result)

    async def _apply_submit_result(self, order_id: int, result: SupplierSubmitResult) -> DeliveryOutcome:
        if not result.accepted or result.state == SupplierState.MANUAL:
            return await self._mark_manual(order_id, result.message or "Supplier requires manual processing")
        async with transaction(self.session):
            order = await self.orders.get_by_id(order_id, lock=True)
            if order is None:
                raise NotFoundError("سفارش پیدا نشد.")
            order.external_order_id = result.external_id
            order.delivery_attempts += 0
            if result.state == SupplierState.FAILED:
                order.status = OrderStatus.FAILED
                order.delivery_status = DeliveryStatus.FAILED
                order.delivery_error = (result.message or "Supplier reported failure")[:1000]
                await self.orders.add_history(
                    order.id,
                    OrderStatus.FAILED,
                    note="تأمین‌کننده تحویل را ناموفق اعلام کرد.",
                    actor_type="system",
                )
                await self.session.flush()
                return DeliveryOutcome(
                    order_id=order.id,
                    state=SupplierState.FAILED,
                    external_id=order.external_order_id,
                    message=result.message,
                )
            if result.state == SupplierState.DELIVERED:
                order.delivery_status = DeliveryStatus.DELIVERED
                await self.session.flush()
                await OrderService(self.session).complete_order(
                    order.id, note="تحویل خودکار تأمین‌کننده تأیید شد."
                )
                return DeliveryOutcome(
                    order_id=order.id,
                    state=SupplierState.DELIVERED,
                    completed=True,
                    external_id=order.external_order_id,
                )
            order.status = OrderStatus.PROCESSING
            order.delivery_status = DeliveryStatus.SUBMITTED
            await self.orders.add_history(
                order.id,
                OrderStatus.PROCESSING,
                note="سفارش به تأمین‌کننده ارسال شد و در انتظار تحویل است.",
                actor_type="system",
            )
            await self.session.flush()
            return DeliveryOutcome(
                order_id=order.id,
                state=SupplierState.PENDING,
                external_id=order.external_order_id,
            )

    async def sync_one(self, order_id: int) -> DeliveryOutcome:
        async with transaction(self.session):
            order = await self.orders.get_by_id(order_id)
            if order is None:
                raise NotFoundError("سفارش پیدا نشد.")
            if order.delivery_status not in {DeliveryStatus.SUBMITTED, DeliveryStatus.PROCESSING}:
                return DeliveryOutcome(
                    order_id=order.id,
                    state=SupplierState.PENDING,
                    completed=order.status == OrderStatus.COMPLETED,
                    external_id=order.external_order_id,
                )
            if not order.external_order_id or not order.supplier_id:
                return DeliveryOutcome(order_id=order.id, state=SupplierState.MANUAL, message="no supplier ref")
            supplier = await self.catalog.get_supplier(order.supplier_id)
            if supplier is None:
                return await self._mark_manual(order.id, "Supplier was removed")
            adapter = self.adapter_resolver(supplier, self.settings)
            request = self._request_for(order)
            external_id = order.external_order_id

        try:
            result = await adapter.get_status(external_id, request)
        except SupplierError as exc:
            logger.info("supplier status check failed order=%s", order_id)
            return DeliveryOutcome(
                order_id=order_id, state=SupplierState.PENDING, message=f"status check failed: {exc}"
            )

        async with transaction(self.session):
            order = await self.orders.get_by_id(order_id, lock=True)
            if order is None:
                raise NotFoundError("سفارش پیدا نشد.")
            if result.state == SupplierState.DELIVERED:
                order.delivery_status = DeliveryStatus.DELIVERED
                order.external_order_id = result.external_id or order.external_order_id
                await self.session.flush()
                await OrderService(self.session).complete_order(
                    order.id, note="وضعیت تحویل از تأمین‌کننده تأیید شد."
                )
                return DeliveryOutcome(
                    order_id=order.id,
                    state=SupplierState.DELIVERED,
                    completed=True,
                    external_id=order.external_order_id,
                )
            if result.state == SupplierState.FAILED:
                order.status = OrderStatus.FAILED
                order.delivery_status = DeliveryStatus.FAILED
                order.delivery_error = (result.message or "Supplier reported failure")[:1000]
                await self.orders.add_history(
                    order.id,
                    OrderStatus.FAILED,
                    note="وضعیت ناموفق از تأمین‌کننده دریافت شد.",
                    actor_type="system",
                )
                await self.session.flush()
                return DeliveryOutcome(
                    order_id=order.id,
                    state=SupplierState.FAILED,
                    external_id=order.external_order_id,
                    message=result.message,
                )
            return DeliveryOutcome(
                order_id=order.id,
                state=SupplierState.PENDING,
                external_id=order.external_order_id,
                message=result.message,
            )

    async def sync_due(self, limit: int = 100) -> list[DeliveryOutcome]:
        async with transaction(self.session):
            orders = await self.orders.delivery_pending(limit=limit)
            order_ids = [order.id for order in orders]
        outcomes: list[DeliveryOutcome] = []
        for order_id in order_ids:
            try:
                outcomes.append(await self.sync_one(order_id))
            except Exception:
                logger.exception("supplier status sync error order=%s", order_id)
        return outcomes
