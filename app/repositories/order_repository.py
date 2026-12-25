from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.enums import DeliveryStatus, OrderStatus
from app.models import Order, OrderItem, OrderStatusHistory


class OrderRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, items: list[dict], **values) -> Order:
        order = Order(**values)
        order.items = [OrderItem(**item) for item in items]
        self.session.add(order)
        await self.session.flush()
        return order

    async def get_by_id(self, order_id: int, *, lock: bool = False) -> Order | None:
        stmt = select(Order).where(Order.id == order_id).options(selectinload(Order.items))
        if lock:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_number(self, order_number: str) -> Order | None:
        return (
            await self.session.execute(
                select(Order).where(Order.order_number == order_number).options(selectinload(Order.items))
            )
        ).scalar_one_or_none()

    async def get_by_tracking(self, tracking_code: str) -> Order | None:
        return (
            await self.session.execute(
                select(Order).where(Order.tracking_code == tracking_code).options(selectinload(Order.items))
            )
        ).scalar_one_or_none()

    async def user_orders(
        self, user_id: int, *, offset: int = 0, limit: int = 5
    ) -> tuple[list[Order], int]:
        total = int(
            (
                await self.session.execute(
                    select(func.count(Order.id)).where(Order.user_id == user_id)
                )
            ).scalar_one()
        )
        rows = list(
            (
                await self.session.execute(
                    select(Order)
                    .where(Order.user_id == user_id)
                    .options(selectinload(Order.items))
                    .order_by(Order.created_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
            ).scalars()
        )
        return rows, total

    async def user_orders_by_status(self, user_id: int, statuses: list[OrderStatus], limit: int = 5) -> list[Order]:
        return list(
            (
                await self.session.execute(
                    select(Order)
                    .where(Order.user_id == user_id, Order.status.in_(statuses))
                    .options(selectinload(Order.items))
                    .order_by(Order.created_at.desc())
                    .limit(limit)
                )
            ).scalars()
        )

    async def add_history(
        self,
        order_id: int,
        status: OrderStatus,
        *,
        note: str | None = None,
        actor_type: str = "system",
        actor_user_id: int | None = None,
        actor_admin_id: int | None = None,
    ) -> None:
        from app.models.base import utcnow

        self.session.add(
            OrderStatusHistory(
                order_id=order_id,
                status=status,
                note=note,
                actor_type=actor_type,
                actor_user_id=actor_user_id,
                actor_admin_id=actor_admin_id,
                created_at=utcnow(),
            )
        )
        await self.session.flush()

    async def history(self, order_id: int, limit: int = 20) -> list[OrderStatusHistory]:
        return list(
            (
                await self.session.execute(
                    select(OrderStatusHistory)
                    .where(OrderStatusHistory.order_id == order_id)
                    .order_by(OrderStatusHistory.created_at.desc())
                    .limit(limit)
                )
            ).scalars()
        )

    async def due_for_expiry(self, now: datetime, limit: int = 100) -> list[Order]:
        return list(
            (
                await self.session.execute(
                    select(Order)
                    .where(
                        Order.status == OrderStatus.AWAITING_PAYMENT,
                        Order.expires_at.is_not(None),
                        Order.expires_at < now,
                    )
                    .options(selectinload(Order.items))
                    .order_by(Order.expires_at)
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
            ).scalars()
        )

    async def delivery_pending(self, limit: int = 100) -> list[Order]:
        return list(
            (
                await self.session.execute(
                    select(Order)
                    .where(
                        Order.external_order_id.is_not(None),
                        Order.delivery_status.in_(
                            [DeliveryStatus.SUBMITTED, DeliveryStatus.PROCESSING]
                        ),
                    )
                    .order_by(Order.updated_at)
                    .limit(limit)
                )
            ).scalars()
        )

    async def admin_search(self, query: str, *, limit: int = 15) -> list[Order]:
        q = query.strip().upper()
        conditions = [Order.order_number == q, Order.tracking_code == q]
        if q.isdigit():
            conditions.append(Order.user_id == int(q))
        return list(
            (
                await self.session.execute(
                    select(Order)
                    .where(or_(*conditions))
                    .options(selectinload(Order.items))
                    .order_by(Order.created_at.desc())
                    .limit(limit)
                )
            ).scalars()
        )

    async def admin_latest(self, status: OrderStatus | None = None, limit: int = 10) -> list[Order]:
        stmt = select(Order).options(selectinload(Order.items)).order_by(Order.created_at.desc()).limit(limit)
        if status:
            stmt = stmt.where(Order.status == status)
        return list((await self.session.execute(stmt)).scalars())

    async def count(self, *, status: OrderStatus | None = None, since: datetime | None = None) -> int:
        stmt = select(func.count(Order.id))
        if status:
            stmt = stmt.where(Order.status == status)
        if since:
            stmt = stmt.where(Order.created_at >= since)
        return int((await self.session.execute(stmt)).scalar_one())

    async def sum_amount(self, *, status: OrderStatus | None = None, since: datetime | None = None) -> int:
        stmt = select(func.coalesce(func.sum(Order.total_amount), 0))
        if status:
            stmt = stmt.where(Order.status == status)
        if since:
            stmt = stmt.where(Order.created_at >= since)
        return int((await self.session.execute(stmt)).scalar_one())

    async def sum_profit(self, *, status: OrderStatus | None = None, since: datetime | None = None) -> int:
        stmt = select(func.coalesce(func.sum(Order.profit_amount), 0))
        if status:
            stmt = stmt.where(Order.status == status)
        if since:
            stmt = stmt.where(Order.created_at >= since)
        return int((await self.session.execute(stmt)).scalar_one())

    async def completed_count_for_referrer(self, referrer_id: int) -> int:
        from app.models import ReferralRelationship

        stmt = (
            select(func.count(func.distinct(Order.user_id)))
            .join(ReferralRelationship, ReferralRelationship.referred_id == Order.user_id)
            .where(
                ReferralRelationship.referrer_id == referrer_id,
                Order.status == OrderStatus.COMPLETED,
            )
        )
        return int((await self.session.execute(stmt)).scalar_one())

    async def referral_volume(self, referrer_id: int) -> int:
        from app.models import ReferralRelationship

        stmt = (
            select(func.coalesce(func.sum(Order.total_amount), 0))
            .join(ReferralRelationship, ReferralRelationship.referred_id == Order.user_id)
            .where(
                ReferralRelationship.referrer_id == referrer_id,
                Order.status == OrderStatus.COMPLETED,
            )
        )
        return int((await self.session.execute(stmt)).scalar_one())
