from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.database import transaction
from app.core.enums import AdminRole, OrderStatus, WalletTransactionType
from app.core.exceptions import NotFoundError, PermissionDeniedError, ValidationError
from app.core.security import role_has_permission
from app.models import Admin
from app.models.base import utcnow
from app.repositories.admin_repository import AdminRepository
from app.repositories.order_repository import OrderRepository
from app.repositories.payment_repository import PaymentRepository
from app.repositories.referral_repository import ReferralRepository
from app.repositories.review_repository import ReviewRepository
from app.repositories.support_repository import SupportRepository
from app.repositories.user_repository import UserRepository
from app.repositories.wallet_repository import WalletRepository
from app.services.order_service import OrderService
from app.services.payment_service import PaymentService, SettlementResult
from app.services.review_service import ReviewService
from app.services.support_service import SupportService
from app.services.user_service import UserService
from app.services.wallet_service import WalletMutation, WalletService


@dataclass(frozen=True)
class AdminIdentity:
    telegram_id: int
    role: AdminRole
    admin_id: int | None = None
    title: str | None = None


@dataclass
class DashboardStats:
    total_users: int
    new_users_today: int
    total_orders: int
    completed_orders: int
    pending_orders: int
    total_sales: int
    total_profit: int
    verified_payments: int
    payments_awaiting_review: int
    open_tickets: int
    pending_reviews: int
    pending_verifications: int


class AdminService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.repo = AdminRepository(session)
        self.users = UserRepository(session)
        self.orders = OrderRepository(session)
        self.payments = PaymentRepository(session)
        self.wallets = WalletRepository(session)
        self.support = SupportRepository(session)
        self.reviews = ReviewRepository(session)
        self.referrals = ReferralRepository(session)

    async def resolve(self, telegram_id: int) -> AdminIdentity | None:
        async with transaction(self.session):
            row = await self.repo.get_by_telegram_id(telegram_id)
            if telegram_id in self.settings.admin_ids:
                return AdminIdentity(
                    telegram_id=telegram_id,
                    role=AdminRole.SUPERADMIN,
                    admin_id=row.id if row else None,
                    title=row.title if row else "ENV superadmin",
                )
            if row is not None and row.is_active:
                return AdminIdentity(
                    telegram_id=telegram_id,
                    role=row.role,
                    admin_id=row.id,
                    title=row.title,
                )
            return None

    @staticmethod
    def require(identity: AdminIdentity | None, permission: str) -> AdminIdentity:
        if identity is None or not role_has_permission(identity.role, permission):
            raise PermissionDeniedError()
        return identity

    async def ensure_env_admins(self) -> None:
        async with transaction(self.session):
            for telegram_id in sorted(self.settings.admin_ids):
                row = await self.repo.get_by_telegram_id(telegram_id)
                if row is None:
                    await self.repo.create(
                        telegram_id=telegram_id,
                        role=AdminRole.SUPERADMIN,
                        title="ENV superadmin",
                        is_active=True,
                    )

    async def _audit(
        self,
        identity: AdminIdentity,
        action: str,
        entity_type: str,
        entity_id: str | None,
        payload: dict | None = None,
    ) -> None:
        await self.repo.audit(
            admin_id=identity.admin_id,
            admin_telegram_id=identity.telegram_id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            payload=payload or {},
            created_at=utcnow(),
        )

    async def audit(
        self,
        identity: AdminIdentity,
        action: str,
        entity_type: str,
        entity_id: str | None = None,
        payload: dict | None = None,
    ) -> None:
        async with transaction(self.session):
            await self._audit(identity, action, entity_type, entity_id, payload)

    async def recent_audit(self, limit: int = 20):
        async with transaction(self.session):
            return await self.repo.recent_audit(limit)

    async def dashboard(self) -> DashboardStats:
        async with transaction(self.session):
            today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
            total_users = await self.users.count()
            new_users = await self.users.count(today_start=today)
            total_orders = await self.orders.count()
            completed = await self.orders.count(status=OrderStatus.COMPLETED)
            pending = (
                await self.orders.count(status=OrderStatus.AWAITING_PAYMENT)
                + await self.orders.count(status=OrderStatus.PAID)
                + await self.orders.count(status=OrderStatus.PROCESSING)
                + await self.orders.count(status=OrderStatus.MANUAL_PENDING)
            )
            sales = await self.orders.sum_amount(status=OrderStatus.COMPLETED)
            profit = await self.orders.sum_profit(status=OrderStatus.COMPLETED)
            verified_payments = await self.payments.sum_verified()
            awaiting_payments = await self.payments.awaiting_review_count()
            open_tickets = await self.support.count_open()
            pending_reviews = await self.reviews.count_pending()
            pending_verifications = len(
                await self.users.list_pending_verifications(limit=1000)
            )
            return DashboardStats(
                total_users=total_users,
                new_users_today=new_users,
                total_orders=total_orders,
                completed_orders=completed,
                pending_orders=pending,
                total_sales=sales,
                total_profit=profit,
                verified_payments=verified_payments,
                payments_awaiting_review=awaiting_payments,
                open_tickets=open_tickets,
                pending_reviews=pending_reviews,
                pending_verifications=pending_verifications,
            )

    async def adjust_wallet(
        self,
        identity: AdminIdentity | None,
        *,
        user_id: int,
        credit: bool,
        amount: int,
        reason: str,
        request_id: str | None = None,
    ) -> WalletMutation:
        identity = self.require(identity, "wallet.adjust")
        if amount <= 0:
            raise ValidationError("مبلغ باید بزرگ‌تر از صفر باشد.")
        reason = (reason or "").strip()
        if len(reason) < 3:
            raise ValidationError("دلیل اصلاح کیف پول را وارد کنید.")
        request_id = request_id or uuid.uuid4().hex
        async with transaction(self.session):
            wallet_service = WalletService(self.session)
            key = f"admin_adjustment:{identity.telegram_id}:{request_id}"
            if credit:
                mutation = await wallet_service.credit(
                    user_id,
                    amount,
                    transaction_type=WalletTransactionType.ADMIN_ADJUSTMENT,
                    idempotency_key=key,
                    description=f"افزایش موجودی توسط مدیر: {reason}",
                    reference_type="admin",
                    reference_id=str(identity.telegram_id),
                    admin_telegram_id=identity.telegram_id,
                )
            else:
                mutation = await wallet_service.debit(
                    user_id,
                    amount,
                    transaction_type=WalletTransactionType.ADMIN_ADJUSTMENT,
                    idempotency_key=key,
                    description=f"کاهش موجودی توسط مدیر: {reason}",
                    reference_type="admin",
                    reference_id=str(identity.telegram_id),
                )
            if mutation.applied:
                await self._audit(
                    identity,
                    "wallet_adjustment",
                    "user",
                    str(user_id),
                    {"credit": credit, "amount": amount, "reason": reason[:300], "request_id": request_id},
                )
            return mutation

    async def refund_order(
        self, identity: AdminIdentity | None, order_id: int, reason: str
    ) -> object:
        identity = self.require(identity, "orders.refund")
        reason = (reason or "").strip()
        if len(reason) < 3:
            raise ValidationError("دلیل بازگشت وجه را وارد کنید.")
        async with transaction(self.session):
            order = await OrderService(self.session).refund_order(
                order_id, admin_id=identity.telegram_id, reason=reason
            )
            await self._audit(
                identity,
                "order_refund",
                "order",
                str(order_id),
                {"reason": reason[:300], "amount": order.total_amount, "store_credit": order.store_credit_amount},
            )
            return order

    async def mark_delivered(
        self, identity: AdminIdentity | None, order_id: int, note: str | None = None
    ):
        identity = self.require(identity, "orders.manage")
        async with transaction(self.session):
            completion = await OrderService(self.session).complete_order(
                order_id, admin_id=identity.telegram_id, note=note
            )
            await self._audit(
                identity, "order_delivered", "order", str(order_id), {"note": (note or "")[:300]}
            )
            return completion

    async def mark_failed(
        self, identity: AdminIdentity | None, order_id: int, reason: str
    ):
        identity = self.require(identity, "orders.manage")
        reason = (reason or "").strip()
        if len(reason) < 3:
            raise ValidationError("دلیل ناموفق‌بودن را وارد کنید.")
        async with transaction(self.session):
            order = await OrderService(self.session).mark_failed(
                order_id, admin_id=identity.telegram_id, reason=reason
            )
            await self._audit(identity, "order_failed", "order", str(order_id), {"reason": reason[:300]})
            return order

    async def approve_payment(
        self, identity: AdminIdentity | None, payment_id: int, note: str | None = None
    ) -> SettlementResult:
        identity = self.require(identity, "payments.manage")
        async with transaction(self.session):
            result = await PaymentService(self.session, self.settings).approve_manual(
                payment_id, admin_id=identity.admin_id, admin_note=note
            )
            await self._audit(
                identity,
                "payment_approved",
                "payment",
                str(payment_id),
                {"amount": result.payment.amount, "user_id": result.payment.user_id},
            )
            return result

    async def reject_payment(
        self, identity: AdminIdentity | None, payment_id: int, reason: str
    ) -> SettlementResult:
        identity = self.require(identity, "payments.manage")
        async with transaction(self.session):
            result = await PaymentService(self.session, self.settings).reject_manual(
                payment_id, admin_id=identity.admin_id, reason=reason
            )
            await self._audit(
                identity, "payment_rejected", "payment", str(payment_id), {"reason": reason[:300]}
            )
            return result

    async def set_blocked(
        self, identity: AdminIdentity | None, user_id: int, blocked: bool, reason: str | None
    ) -> object:
        identity = self.require(identity, "users.manage")
        async with transaction(self.session):
            user = await UserService(self.session).set_blocked(user_id, blocked, reason)
            await self._audit(
                identity,
                "user_block" if blocked else "user_unblock",
                "user",
                str(user_id),
                {"reason": (reason or "")[:300]},
            )
            return user

    async def decide_verification(
        self,
        identity: AdminIdentity | None,
        verification_id: int,
        *,
        approve: bool,
        note: str | None = None,
    ) -> object:
        identity = self.require(identity, "users.manage")
        async with transaction(self.session):
            user = await UserService(self.session).decide_verification(
                verification_id, approve=approve, admin_id=identity.admin_id, admin_note=note
            )
            await self._audit(
                identity,
                "verification_approved" if approve else "verification_rejected",
                "user",
                str(user.id),
                {"verification_id": verification_id, "note": (note or "")[:300]},
            )
            return user

    async def close_ticket(self, identity: AdminIdentity | None, ticket_id: int):
        identity = self.require(identity, "support.manage")
        async with transaction(self.session):
            ticket = await SupportService(self.session).close(ticket_id, admin_id=identity.admin_id)
            await self._audit(identity, "ticket_closed", "support_ticket", str(ticket_id))
            return ticket

    async def decide_review(
        self,
        identity: AdminIdentity | None,
        review_id: int,
        *,
        approve: bool,
        note: str | None = None,
    ):
        identity = self.require(identity, "reviews.manage")
        async with transaction(self.session):
            review = await ReviewService(self.session).decide(
                review_id, approve=approve, admin_id=identity.admin_id, note=note
            )
            await self._audit(
                identity,
                "review_approved" if approve else "review_rejected",
                "customer_review",
                str(review_id),
            )
            return review

    async def add_admin(
        self,
        identity: AdminIdentity | None,
        *,
        telegram_id: int,
        role: AdminRole,
        title: str | None = None,
    ) -> Admin:
        identity = self.require(identity, "admins.manage")
        if telegram_id <= 0:
            raise ValidationError("شناسه تلگرام معتبر نیست.")
        async with transaction(self.session):
            row = await self.repo.get_by_telegram_id(telegram_id)
            if row is None:
                row = await self.repo.create(
                    telegram_id=telegram_id,
                    role=role,
                    title=title,
                    is_active=True,
                    created_by_admin_id=identity.admin_id,
                )
            else:
                row.role = role
                row.title = title or row.title
                row.is_active = True
            await self._audit(
                identity,
                "admin_upserted",
                "admin",
                str(telegram_id),
                {"role": role.value, "title": (title or "")[:100]},
            )
            return row

    async def set_admin_active(self, identity: AdminIdentity | None, telegram_id: int, active: bool) -> Admin:
        identity = self.require(identity, "admins.manage")
        if telegram_id in self.settings.admin_ids:
            raise ValidationError("مدیر تعریف‌شده در متغیرهای محیطی از این پنل قابل غیرفعال‌سازی نیست.")
        async with transaction(self.session):
            row = await self.repo.get_by_telegram_id(telegram_id)
            if row is None:
                raise NotFoundError("مدیر پیدا نشد.")
            row.is_active = active
            await self._audit(
                identity, "admin_activated" if active else "admin_deactivated", "admin", str(telegram_id)
            )
            return row

    async def list_admins(self) -> list[Admin]:
        async with transaction(self.session):
            return await self.repo.list_all()

    async def wallet_totals(self) -> dict[str, int]:
        async with transaction(self.session):
            return await self.wallets.totals()

    @staticmethod
    def _mask_address(value: str) -> str:
        if not value:
            return "—"
        if len(value) <= 12:
            return value[:4] + "…" + value[-4:]
        return value[:8] + "…" + value[-6:]


    async def referral_management(self, status=None, limit: int = 20):
        async with transaction(self.session):
            return await self.referrals.commissions_for_admin(status=status, limit=limit)

    async def ton_status(self, identity: AdminIdentity | None = None) -> dict:
        if identity is not None:
            self.require(identity, "dashboard.view")
        from app.config import get_settings
        from app.integrations.ton.service import TonService
        from app.repositories.ton_repository import TonRepository

        settings = get_settings()
        service = TonService(settings)
        connectivity = await service.check_connectivity()
        repo = TonRepository(self.session)
        state = await repo.get_state(settings.ton_network, settings.ton_destination_address)
        count = await repo.count(settings.ton_network)
        return {
            "configured": service.configured(),
            "monitor_enabled": settings.ton_monitor_enabled,
            "network": settings.ton_network,
            "api_url": settings.toncenter_api_url,
            "destination_configured": bool(settings.ton_destination_address.strip()),
            "destination_masked": self._mask_address(settings.ton_destination_address),
            "connectivity": connectivity,
            "last_success_at": state.last_success_at if state else None,
            "last_error": state.last_error if state else None,
            "last_logical_time": state.last_logical_time if state else None,
            "monitored_transactions": count,
        }

    async def toggle_category(self, identity: AdminIdentity | None, category_id: int) -> object:
        identity = self.require(identity, "catalog.manage")
        async with transaction(self.session):
            from app.repositories.catalog_repository import CatalogRepository

            category = await CatalogRepository(self.session).get_category(category_id, lock=True)
            if category is None:
                raise NotFoundError("دسته‌بندی پیدا نشد.")
            category.is_active = not category.is_active
            await self._audit(identity, "category_toggled", "product_category", str(category_id), {"active": category.is_active})
            return category

    async def toggle_product(self, identity: AdminIdentity | None, product_id: int) -> object:
        identity = self.require(identity, "catalog.manage")
        async with transaction(self.session):
            from app.repositories.catalog_repository import CatalogRepository

            product = await CatalogRepository(self.session).get_product(product_id, lock=True)
            if product is None:
                raise NotFoundError("محصول پیدا نشد.")
            product.is_active = not product.is_active
            if product.is_active:
                product.deleted_at = None
            await self._audit(identity, "product_toggled", "product", str(product_id), {"active": product.is_active})
            return product

    async def update_product_price(self, identity: AdminIdentity | None, product_id: int, price: int, cost: int | None = None) -> object:
        identity = self.require(identity, "catalog.manage")
        if price < 0 or (cost is not None and cost < 0):
            raise ValidationError("قیمت نمی‌تواند منفی باشد.")
        async with transaction(self.session):
            from app.repositories.catalog_repository import CatalogRepository

            product = await CatalogRepository(self.session).get_product(product_id, lock=True)
            if product is None:
                raise NotFoundError("محصول پیدا نشد.")
            product.price = price
            if cost is not None:
                product.cost_price = cost
            await self._audit(identity, "product_price_updated", "product", str(product_id), {"price": price, "cost": cost})
            return product

    async def update_product_quantity(self, identity: AdminIdentity | None, product_id: int, min_q: int, max_q: int) -> object:
        identity = self.require(identity, "catalog.manage")
        if min_q < 1 or max_q < min_q:
            raise ValidationError("محدوده تعداد نامعتبر است.")
        async with transaction(self.session):
            from app.repositories.catalog_repository import CatalogRepository

            product = await CatalogRepository(self.session).get_product(product_id, lock=True)
            if product is None:
                raise NotFoundError("محصول پیدا نشد.")
            product.min_quantity = min_q
            product.max_quantity = max_q
            await self._audit(identity, "product_quantity_updated", "product", str(product_id), {"min": min_q, "max": max_q})
            return product

    async def update_product_supplier(self, identity: AdminIdentity | None, product_id: int, supplier_id: int | None) -> object:
        identity = self.require(identity, "catalog.manage")
        async with transaction(self.session):
            from app.repositories.catalog_repository import CatalogRepository

            product = await CatalogRepository(self.session).get_product(product_id, lock=True)
            if product is None:
                raise NotFoundError("محصول پیدا نشد.")
            if supplier_id is not None:
                supplier = await CatalogRepository(self.session).get_supplier(supplier_id)
                if supplier is None:
                    raise NotFoundError("تأمین‌کننده پیدا نشد.")
            product.supplier_id = supplier_id
            await self._audit(identity, "product_supplier_updated", "product", str(product_id), {"supplier_id": supplier_id})
            return product

    async def deactivate_product(self, identity: AdminIdentity | None, product_id: int) -> object:
        identity = self.require(identity, "catalog.manage")
        async with transaction(self.session):
            from datetime import datetime

            from app.repositories.catalog_repository import CatalogRepository

            product = await CatalogRepository(self.session).get_product(product_id, lock=True)
            if product is None:
                raise NotFoundError("محصول پیدا نشد.")
            product.is_active = False
            product.deleted_at = datetime.now(UTC)
            await self._audit(identity, "product_deactivated", "product", str(product_id))
            return product

    async def toggle_supplier(self, identity: AdminIdentity | None, supplier_id: int) -> object:
        identity = self.require(identity, "suppliers.manage" if False else "catalog.manage")
        async with transaction(self.session):
            from app.repositories.catalog_repository import CatalogRepository

            supplier = await CatalogRepository(self.session).get_supplier(supplier_id, lock=True)
            if supplier is None:
                raise NotFoundError("تأمین‌کننده پیدا نشد.")
            supplier.is_active = not supplier.is_active
            await self._audit(identity, "supplier_toggled", "supplier", str(supplier_id), {"active": supplier.is_active})
            return supplier

    async def create_discount(self, identity: AdminIdentity | None, **kwargs) -> object:
        identity = self.require(identity, "discounts.manage")
        async with transaction(self.session):
            from app.services.discount_service import DiscountService

            discount = await DiscountService(self.session).create_code(created_by_admin_id=identity.admin_id, **kwargs)
            await self._audit(identity, "discount_created", "discount_code", str(discount.id), {"code": discount.code})
            return discount

    async def deactivate_discount(self, identity: AdminIdentity | None, code_id: int) -> object:
        identity = self.require(identity, "discounts.manage")
        async with transaction(self.session):
            from app.services.discount_service import DiscountService

            code = await DiscountService(self.session).set_active(code_id, False)
            await self._audit(identity, "discount_deactivated", "discount_code", str(code_id))
            return code

    async def reopen_ticket(self, identity: AdminIdentity | None, ticket_id: int) -> object:
        identity = self.require(identity, "support.manage")
        async with transaction(self.session):
            from app.repositories.support_repository import SupportRepository

            ticket = await SupportRepository(self.session).get_ticket(ticket_id, lock=True)
            if ticket is None:
                raise NotFoundError("تیکت پیدا نشد.")
            ticket.status = __import__("app.core.enums", fromlist=["SupportTicketStatus"]).SupportTicketStatus.OPEN
            ticket.closed_at = None
            await self._audit(identity, "ticket_reopened", "support_ticket", str(ticket_id))
            return ticket

    async def reports(self, identity: AdminIdentity | None, period_days: int = 30) -> dict:
        identity = self.require(identity, "dashboard.view")
        from datetime import datetime, timedelta

        since = datetime.now(UTC) - timedelta(days=period_days)
        async with transaction(self.session):
            from app.repositories.order_repository import OrderRepository
            from app.repositories.payment_repository import PaymentRepository
            from app.repositories.user_repository import UserRepository

            orders = OrderRepository(self.session)
            users = UserRepository(self.session)
            payments = PaymentRepository(self.session)
            total_orders = await orders.count(since=since)
            completed = await orders.count(status=__import__("app.core.enums", fromlist=["OrderStatus"]).OrderStatus.COMPLETED, since=since)
            sales = await orders.sum_amount(status=__import__("app.core.enums", fromlist=["OrderStatus"]).OrderStatus.COMPLETED, since=since)
            profit = await orders.sum_profit(status=__import__("app.core.enums", fromlist=["OrderStatus"]).OrderStatus.COMPLETED, since=since)
            new_users = await users.count(today_start=since)
            verified_payments = await payments.sum_verified(since=since)
            return {
                "period_days": period_days,
                "total_orders": total_orders,
                "completed_orders": completed,
                "sales": sales,
                "profit": profit,
                "new_users": new_users,
                "verified_payments": verified_payments,
            }

    async def revenue_by_product(self, identity: AdminIdentity | None, limit: int = 10) -> list:
        identity = self.require(identity, "dashboard.view")
        async with transaction(self.session):
            from sqlalchemy import func, select

            from app.models import Order, OrderItem

            stmt = (
                select(OrderItem.product_name, func.count(OrderItem.id), func.coalesce(func.sum(OrderItem.line_total), 0))
                .join(Order, Order.id == OrderItem.order_id)
                .where(Order.status == "completed")
                .group_by(OrderItem.product_name)
                .order_by(func.sum(OrderItem.line_total).desc())
                .limit(limit)
            )
            rows = (await self.session.execute(stmt)).all()
            return [(str(r[0]), int(r[1]), int(r[2])) for r in rows]

    async def create_product(self, identity: AdminIdentity | None, **values) -> object:
        identity = self.require(identity, "catalog.manage")
        async with transaction(self.session):
            from app.repositories.catalog_repository import CatalogRepository

            product = await CatalogRepository(self.session).create_product(**values)
            await self._audit(identity, "product_created", "product", str(product.id), {"name": values.get("name_fa")})
            return product

    async def create_supplier(self, identity: AdminIdentity | None, **values) -> object:
        identity = self.require(identity, "catalog.manage")
        async with transaction(self.session):
            from app.repositories.catalog_repository import CatalogRepository

            supplier = await CatalogRepository(self.session).create_supplier(**values)
            await self._audit(identity, "supplier_created", "supplier", str(supplier.id), {"code": values.get("code")})
            return supplier

    async def update_supplier_config(self, identity: AdminIdentity | None, supplier_id: int, config: dict, credentials_encrypted: str | None) -> object:
        identity = self.require(identity, "catalog.manage")
        async with transaction(self.session):
            from app.repositories.catalog_repository import CatalogRepository

            supplier = await CatalogRepository(self.session).get_supplier(supplier_id, lock=True)
            if supplier is None:
                raise NotFoundError("تأمین‌کننده پیدا نشد.")
            supplier.config = config
            if credentials_encrypted is not None:
                supplier.credentials_encrypted = credentials_encrypted
            await self._audit(identity, "supplier_config_updated", "supplier", str(supplier_id))
            return supplier
