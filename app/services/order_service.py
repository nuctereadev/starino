from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import transaction
from app.core.enums import (
    DeliveryStatus,
    OrderPaymentStatus,
    OrderStatus,
    PaymentMethod,
    PaymentStatus,
    WalletTransactionType,
)
from app.core.exceptions import (
    InvalidStateError,
    NotFoundError,
    PriceChangedError,
    ValidationError,
)
from app.core.security import generate_order_number, generate_tracking_code
from app.models import Order, Product
from app.models.base import utcnow
from app.repositories.catalog_repository import CatalogRepository
from app.repositories.order_repository import OrderRepository
from app.repositories.payment_repository import PaymentRepository
from app.repositories.user_repository import UserRepository
from app.repositories.wallet_repository import WalletRepository
from app.services.discount_service import DiscountCalculation, DiscountService
from app.services.referral_service import ReferralService
from app.services.settings_service import SettingsService
from app.services.wallet_service import WalletService
from app.utils.validators import normalize_destination


@dataclass
class Quote:
    product: Product
    quantity: int
    destination: str
    destination_note: str | None
    subtotal: int
    discount: DiscountCalculation
    use_store_credit: bool
    store_credit_available: int
    store_credit_amount: int
    cost: int
    total: int
    profit: int


@dataclass
class OrderCompletion:
    order: Order
    commission: object | None = None


class OrderService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.orders = OrderRepository(session)
        self.products = CatalogRepository(session)
        self.users = UserRepository(session)
        self.wallets = WalletRepository(session)
        self.payments = PaymentRepository(session)
        self.wallet_service = WalletService(session)
        self.discount_service = DiscountService(session)
        self.settings = SettingsService(session)

    async def _load_product(self, product_id: int, *, lock: bool = False) -> Product:
        product = await self.products.get_product(product_id, lock=lock)
        if product is None or product.deleted_at is not None:
            raise NotFoundError("محصول پیدا نشد.")
        if not product.is_active:
            raise ValidationError("این محصول در حال حاضر فعال نیست.")
        if product.category is None or not product.category.is_active:
            raise ValidationError("دسته‌بندی این محصول غیرفعال است.")
        return product

    def _validate_quantity(self, product: Product, quantity: int) -> None:
        if not isinstance(quantity, int) or isinstance(quantity, bool):
            raise ValidationError("تعداد باید عدد صحیح باشد.")
        if quantity < product.min_quantity or quantity > product.max_quantity:
            raise ValidationError(
                f"تعداد باید بین {product.min_quantity} و {product.max_quantity} باشد."
            )

    async def quote(
        self,
        *,
        user_id: int,
        product_id: int,
        quantity: int,
        destination: str,
        destination_note: str | None = None,
        discount_code: str | None = None,
        use_store_credit: bool = False,
    ) -> Quote:
        async with transaction(self.session):
            product = await self._load_product(product_id)
            self._validate_quantity(product, quantity)
            from app.utils.enums import enum_value

            destination = normalize_destination(enum_value(product.destination_kind), destination)
            note = (destination_note or "").strip()[:500] or None
            subtotal = int(product.price) * quantity
            discount = await self.discount_service.calculate(
                discount_code,
                user_id=user_id,
                subtotal=subtotal,
                category_id=product.category_id,
            )
            wallet = await self.wallets.get_or_create(user_id)
            after_discount = max(0, subtotal - discount.amount)
            store_credit = min(wallet.discount_balance, after_discount) if use_store_credit else 0
            total = max(0, after_discount - store_credit)
            cost = int(product.cost_price) * quantity
            profit = max(0, after_discount - cost)
            return Quote(
                product=product,
                quantity=quantity,
                destination=destination,
                destination_note=note,
                subtotal=subtotal,
                discount=discount,
                use_store_credit=use_store_credit,
                store_credit_available=wallet.discount_balance,
                store_credit_amount=store_credit,
                cost=cost,
                total=total,
                profit=profit,
            )

    async def create_order(
        self,
        *,
        user_id: int,
        product_id: int,
        quantity: int,
        destination: str,
        destination_note: str | None = None,
        discount_code: str | None = None,
        use_store_credit: bool = False,
        expected_total: int | None = None,
        actor_admin_id: int | None = None,
    ) -> Order:
        async with transaction(self.session):
            user = await self.users.get_by_id(user_id, lock=True)
            if user is None:
                raise NotFoundError("کاربر پیدا نشد.")
            if user.is_blocked:
                raise InvalidStateError("حساب کاربری محدود است.")
            product = await self._load_product(product_id, lock=True)
            self._validate_quantity(product, quantity)
            from app.utils.enums import enum_value

            destination = normalize_destination(enum_value(product.destination_kind), destination)
            note = (destination_note or "").strip()[:500] or None
            subtotal = int(product.price) * quantity
            discount = await self.discount_service.calculate(
                discount_code,
                user_id=user_id,
                subtotal=subtotal,
                category_id=product.category_id,
            )
            wallet = await self.wallets.get_or_create(user_id, lock=True)
            after_discount = max(0, subtotal - discount.amount)
            store_credit = min(wallet.discount_balance, after_discount) if use_store_credit else 0
            total = max(0, after_discount - store_credit)
            if expected_total is not None and total != expected_total:
                raise PriceChangedError()

            order_number = generate_order_number()
            tracking_code = generate_tracking_code()
            for _ in range(10):
                if (
                    await self.orders.get_by_number(order_number) is None
                    and await self.orders.get_by_tracking(tracking_code) is None
                ):
                    break
                order_number = generate_order_number()
                tracking_code = generate_tracking_code()
            else:
                raise ValidationError("ساخت شماره سفارش ممکن نشد؛ دوباره تلاش کنید.")

            expiry_minutes = max(5, await self.settings.get_int("order_expiry_minutes", 60))
            now = utcnow()
            order = await self.orders.create(
                items=[
                    {
                        "product_id": product.id,
                        "product_name": product.name_fa,
                        "product_type": product.product_type,
                        "quantity": quantity,
                        "unit_price": int(product.price),
                        "unit_cost": int(product.cost_price),
                        "line_total": subtotal,
                        "destination": destination,
                        "extra": {"external_code": product.external_code},
                    }
                ],
                sales_channel="telegram_bot",
                order_number=order_number,
                tracking_code=tracking_code,
                user_id=user_id,
                status=OrderStatus.AWAITING_PAYMENT,
                payment_status=OrderPaymentStatus.UNPAID,
                delivery_status=DeliveryStatus.PENDING,
                subtotal=subtotal,
                discount_amount=discount.amount,
                store_credit_amount=store_credit,
                total_amount=total,
                cost_amount=int(product.cost_price) * quantity,
                profit_amount=0,
                discount_code_id=discount.code.id if discount.code else None,
                payment_method=None,
                destination=destination,
                destination_note=note,
                delivery_mode=product.delivery_mode,
                supplier_id=product.supplier_id,
                external_order_id=None,
                delivery_idempotency_key=f"delivery:{order_number}",
                delivery_attempts=0,
                expires_at=now + timedelta(minutes=expiry_minutes),
                created_at=now,
                updated_at=now,
            )
            if discount.code is not None:
                reserved_amount = await self.discount_service.reserve(
                    discount.code.code,
                    user_id=user_id,
                    subtotal=subtotal,
                    category_id=product.category_id,
                    order_id=order.id,
                )
                if reserved_amount != discount.amount:
                    raise PriceChangedError()
                order.discount_amount = reserved_amount
            if store_credit > 0:
                mutation = await self.wallet_service.discount_debit(
                    user_id,
                    store_credit,
                    idempotency_key=f"order_store_credit:{order.id}",
                    description=f"استفاده از اعتبار تخفیف در سفارش {order.order_number}",
                    reference_type="order",
                    reference_id=str(order.id),
                )
                order.store_credit_amount = mutation.transaction.amount
            await self.orders.add_history(
                order.id,
                OrderStatus.AWAITING_PAYMENT,
                note="سفارش ایجاد شد و در انتظار پرداخت است.",
                actor_type="admin" if actor_admin_id else "user",
                actor_user_id=None if actor_admin_id else user_id,
                actor_admin_id=actor_admin_id,
            )
            await self.session.flush()
            return order

    async def set_external_payment_method(self, order_id: int, method: PaymentMethod) -> None:
        async with transaction(self.session):
            order = await self.orders.get_by_id(order_id, lock=True)
            if order is not None and order.status == OrderStatus.AWAITING_PAYMENT:
                order.payment_method = method.value

    async def pay_with_wallet(
        self,
        order_id: int,
        *,
        user_id: int | None = None,
        method: PaymentMethod | None = None,
        actor_admin_id: int | None = None,
    ) -> Order:
        async with transaction(self.session):
            order = await self.orders.get_by_id(order_id, lock=True)
            if order is None:
                raise NotFoundError("سفارش پیدا نشد.")
            if user_id is not None and order.user_id != user_id:
                raise NotFoundError("سفارش پیدا نشد.")
            if order.status == OrderStatus.COMPLETED:
                return order
            if order.status not in {OrderStatus.AWAITING_PAYMENT, OrderStatus.PAID}:
                raise InvalidStateError("سفارش در وضعیت قابل پرداخت نیست.")
            if order.status == OrderStatus.PAID:
                return order
            if order.expires_at and order.expires_at < utcnow():
                await self._cancel_locked(
                    order,
                    reason="انقضای مهلت پرداخت",
                    actor_type="system",
                    actor_admin_id=None,
                    actor_user_id=None,
                )
                raise InvalidStateError("مهلت پرداخت این سفارش به پایان رسیده است.")

            if order.total_amount > 0:
                await self.wallet_service.debit(
                    order.user_id,
                    order.total_amount,
                    transaction_type=WalletTransactionType.PURCHASE,
                    idempotency_key=f"order_purchase:{order.id}",
                    description=f"پرداخت سفارش {order.order_number}",
                    reference_type="order",
                    reference_id=str(order.id),
                )

            await self.payments.create(
                user_id=order.user_id,
                order_id=order.id,
                purpose="order_settlement",
                method=method or PaymentMethod.WALLET,
                provider="wallet",
                amount=order.total_amount,
                currency="IRT",
                status=PaymentStatus.VERIFIED,
                idempotency_key=f"wallet_payment:{order.id}",
                provider_payload={"source": "wallet"},
                verified_amount=order.total_amount,
                verified_at=utcnow(),
                created_at=utcnow(),
                updated_at=utcnow(),
            )
            order.status = OrderStatus.PAID
            order.payment_status = OrderPaymentStatus.PAID
            order.payment_method = (method or PaymentMethod.WALLET).value
            order.paid_at = utcnow()
            await self.discount_service.consume_for_order(order.id)
            await self.orders.add_history(
                order.id,
                OrderStatus.PAID,
                note="پرداخت از کیف پول با موفقیت ثبت شد.",
                actor_type="admin" if actor_admin_id else "system",
                actor_user_id=user_id,
                actor_admin_id=actor_admin_id,
            )
            await self.session.flush()
            return order

    async def mark_paid(
        self,
        order_id: int,
        *,
        user_id: int | None = None,
        method: PaymentMethod,
        payment_id: int | None = None,
        actor_admin_id: int | None = None,
    ) -> Order:
        async with transaction(self.session):
            order = await self.orders.get_by_id(order_id, lock=True)
            if order is None:
                raise NotFoundError("سفارش پیدا نشد.")
            if user_id is not None and order.user_id != user_id:
                raise NotFoundError("سفارش پیدا نشد.")
            if order.status == OrderStatus.COMPLETED:
                return order
            if order.status not in {OrderStatus.AWAITING_PAYMENT, OrderStatus.PAID}:
                raise InvalidStateError("سفارش در وضعیت قابل پرداخت نیست.")
            if order.status == OrderStatus.PAID:
                return order
            if order.expires_at and order.expires_at < utcnow():
                await self._cancel_locked(
                    order,
                    reason="انقضای مهلت پرداخت",
                    actor_type="system",
                    actor_admin_id=None,
                    actor_user_id=None,
                )
                raise InvalidStateError("مهلت پرداخت این سفارش به پایان رسیده است.")
            order.status = OrderStatus.PAID
            order.payment_status = OrderPaymentStatus.PAID
            order.payment_method = method.value
            order.paid_at = utcnow()
            await self.discount_service.consume_for_order(order.id)
            await self.orders.add_history(
                order.id,
                OrderStatus.PAID,
                note=f"پرداخت با {method.value} ثبت شد.",
                actor_type="admin" if actor_admin_id else "system",
                actor_user_id=user_id,
                actor_admin_id=actor_admin_id,
            )
            await self.session.flush()
            return order

    async def _release_reservations(self, order: Order, *, refund_store_credit: bool) -> None:
        await self.discount_service.release_for_order(order.id)
        if refund_store_credit and order.store_credit_amount > 0:
            await self.wallet_service.discount_credit(
                order.user_id,
                order.store_credit_amount,
                idempotency_key=f"order_store_credit_refund:{order.id}",
                description=f"بازگشت اعتبار تخفیف سفارش {order.order_number}",
                transaction_type=WalletTransactionType.DISCOUNT_REFUND,
                reference_type="order",
                reference_id=str(order.id),
            )
        pending = await self.payments.pending_for_order(
            order.id, method=PaymentMethod.ONLINE_GATEWAY
        )
        for payment in pending:
            payment.status = PaymentStatus.EXPIRED
        pending_crypto = await self.payments.pending_for_order(order.id, method=PaymentMethod.CRYPTO)
        for payment in pending_crypto:
            payment.status = PaymentStatus.EXPIRED

    async def _cancel_locked(
        self,
        order: Order,
        *,
        reason: str,
        actor_type: str,
        actor_user_id: int | None,
        actor_admin_id: int | None,
    ) -> Order:
        if order.status != OrderStatus.AWAITING_PAYMENT:
            raise InvalidStateError("تنها سفارش پرداخت‌نشده قابل لغو است.")
        await self._release_reservations(order, refund_store_credit=True)
        order.status = OrderStatus.CANCELLED
        order.delivery_status = DeliveryStatus.CANCELLED
        order.cancelled_at = utcnow()
        await self.orders.add_history(
            order.id,
            OrderStatus.CANCELLED,
            note=reason,
            actor_type=actor_type,
            actor_user_id=actor_user_id,
            actor_admin_id=actor_admin_id,
        )
        await self.session.flush()
        return order

    async def cancel_unpaid(
        self,
        order_id: int,
        *,
        user_id: int | None = None,
        admin_id: int | None = None,
        reason: str = "لغو توسط کاربر",
    ) -> Order:
        async with transaction(self.session):
            order = await self.orders.get_by_id(order_id, lock=True)
            if order is None:
                raise NotFoundError("سفارش پیدا نشد.")
            if user_id is not None and order.user_id != user_id:
                raise NotFoundError("سفارش پیدا نشد.")
            return await self._cancel_locked(
                order,
                reason=reason,
                actor_type="admin" if admin_id else ("user" if user_id else "system"),
                actor_user_id=user_id,
                actor_admin_id=admin_id,
            )

    async def complete_order(
        self,
        order_id: int,
        *,
        admin_id: int | None = None,
        note: str | None = None,
    ) -> OrderCompletion:
        async with transaction(self.session):
            order = await self.orders.get_by_id(order_id, lock=True)
            if order is None:
                raise NotFoundError("سفارش پیدا نشد.")
            if order.status == OrderStatus.COMPLETED:
                commission = await ReferralService(self.session).repo.get_commission_by_order(order.id)
                return OrderCompletion(order=order, commission=commission)
            if order.status not in {
                OrderStatus.PAID,
                OrderStatus.PROCESSING,
                OrderStatus.MANUAL_PENDING,
            }:
                raise InvalidStateError("سفارش در وضعیت قابل تکمیل نیست.")
            order.status = OrderStatus.COMPLETED
            order.payment_status = OrderPaymentStatus.PAID
            order.delivery_status = DeliveryStatus.DELIVERED
            order.completed_at = utcnow()
            order.profit_amount = max(0, order.subtotal - order.discount_amount - order.cost_amount)
            await self.discount_service.consume_for_order(order.id)
            await self.orders.add_history(
                order.id,
                OrderStatus.COMPLETED,
                note=note or "سفارش تکمیل شد.",
                actor_type="admin" if admin_id else "system",
                actor_admin_id=admin_id,
            )
            await self.session.flush()
            commission = await ReferralService(self.session).accrue_for_order(order)
            try:
                from app.services.reporting_service import GroupReportingService

                await GroupReportingService(self.session).enqueue_purchase_report(order)
            except Exception:
                pass
            return OrderCompletion(order=order, commission=commission)

    async def mark_failed(self, order_id: int, *, admin_id: int, reason: str) -> Order:
        async with transaction(self.session):
            order = await self.orders.get_by_id(order_id, lock=True)
            if order is None:
                raise NotFoundError("سفارش پیدا نشد.")
            if order.status not in {OrderStatus.PAID, OrderStatus.PROCESSING, OrderStatus.MANUAL_PENDING}:
                raise InvalidStateError("سفارش در وضعیت قابل ناموفق‌شدن نیست.")
            order.status = OrderStatus.FAILED
            order.delivery_status = DeliveryStatus.FAILED
            order.delivery_error = reason[:1000]
            await self.orders.add_history(
                order.id,
                OrderStatus.FAILED,
                note=reason,
                actor_type="admin",
                actor_admin_id=admin_id,
            )
            await self.session.flush()
            return order

    async def refund_order(self, order_id: int, *, admin_id: int, reason: str) -> Order:
        async with transaction(self.session):
            order = await self.orders.get_by_id(order_id, lock=True)
            if order is None:
                raise NotFoundError("سفارش پیدا نشد.")
            if order.status == OrderStatus.REFUNDED:
                return order
            if order.status == OrderStatus.AWAITING_PAYMENT:
                raise InvalidStateError("سفارش پرداخت‌نشده را لغو کنید، نه بازگشت وجه.")
            if order.status not in {
                OrderStatus.PAID,
                OrderStatus.PROCESSING,
                OrderStatus.MANUAL_PENDING,
                OrderStatus.COMPLETED,
                OrderStatus.FAILED,
            }:
                raise InvalidStateError("سفارش در وضعیت قابل بازگشت وجه نیست.")
            if order.total_amount > 0:
                await self.wallet_service.credit(
                    order.user_id,
                    order.total_amount,
                    transaction_type=WalletTransactionType.REFUND,
                    idempotency_key=f"order_refund:{order.id}",
                    description=f"بازگشت وجه سفارش {order.order_number}",
                    reference_type="order",
                    reference_id=str(order.id),
                )
            if order.store_credit_amount > 0:
                await self.wallet_service.discount_credit(
                    order.user_id,
                    order.store_credit_amount,
                    idempotency_key=f"order_store_credit_refund:{order.id}",
                    description=f"بازگشت اعتبار تخفیف سفارش {order.order_number}",
                    transaction_type=WalletTransactionType.DISCOUNT_REFUND,
                    reference_type="order",
                    reference_id=str(order.id),
                )
            order.status = OrderStatus.REFUNDED
            order.payment_status = OrderPaymentStatus.REFUNDED
            order.refunded_at = utcnow()
            order.admin_note = (order.admin_note + "\n" if order.admin_note else "") + reason
            await self.orders.add_history(
                order.id,
                OrderStatus.REFUNDED,
                note=reason,
                actor_type="admin",
                actor_admin_id=admin_id,
            )
            await self.session.flush()
            await ReferralService(self.session).reverse_for_order(order.id, reason)
            for payment in await self.payments.pending_for_order(order.id):
                if payment.status == PaymentStatus.PENDING:
                    payment.status = PaymentStatus.EXPIRED
            await self.session.flush()
            return order

    async def get_for_user(self, order_id: int, user_id: int) -> Order:
        async with transaction(self.session):
            order = await self.orders.get_by_id(order_id)
            if order is None or order.user_id != user_id:
                raise NotFoundError("سفارش پیدا نشد.")
            await self.session.refresh(order)
            return order

    async def track(self, user_id: int, tracking_code: str) -> Order:
        async with transaction(self.session):
            order = await self.orders.get_by_tracking(tracking_code)
            if order is None or order.user_id != user_id:
                raise NotFoundError("سفارشی با این کد پیگیری برای شما پیدا نشد.")
            await self.session.refresh(order)
            return order

    async def recent(self, user_id: int, page: int = 0, per_page: int = 5):
        async with transaction(self.session):
            return await self.orders.user_orders(user_id, offset=page * per_page, limit=per_page)

    async def pending_for_user(self, user_id: int, limit: int = 5) -> list[Order]:
        async with transaction(self.session):
            return await self.orders.user_orders_by_status(
                user_id, [OrderStatus.AWAITING_PAYMENT, OrderStatus.PAID, OrderStatus.MANUAL_PENDING], limit
            )

    async def admin_search(self, query: str) -> list[Order]:
        async with transaction(self.session):
            return await self.orders.admin_search(query)

    async def admin_latest(self, status: OrderStatus | None = None, limit: int = 10) -> list[Order]:
        async with transaction(self.session):
            return await self.orders.admin_latest(status=status, limit=limit)

    async def history(self, order_id: int):
        async with transaction(self.session):
            return await self.orders.history(order_id)

    async def expire_due(self, limit: int = 100) -> list[Order]:
        now = utcnow()
        async with transaction(self.session):
            orders = await self.orders.due_for_expiry(now, limit=limit)
            expired: list[Order] = []
            for order in orders:
                if order.status != OrderStatus.AWAITING_PAYMENT:
                    continue
                try:
                    await self._cancel_locked(
                        order,
                        reason="مهلت پرداخت به پایان رسید.",
                        actor_type="system",
                        actor_user_id=None,
                        actor_admin_id=None,
                    )
                    expired.append(order)
                except InvalidStateError:
                    continue
            return expired
