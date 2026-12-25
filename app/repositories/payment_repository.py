from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import PaymentMethod, PaymentStatus
from app.models import Payment, PaymentEvent


class PaymentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, **values) -> Payment:
        payment = Payment(**values)
        self.session.add(payment)
        await self.session.flush()
        return payment

    async def get_by_id(self, payment_id: int, *, lock: bool = False) -> Payment | None:
        stmt = select(Payment).where(Payment.id == payment_id)
        if lock:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_public_id(self, public_id) -> Payment | None:
        return (
            await self.session.execute(select(Payment).where(Payment.public_id == public_id))
        ).scalar_one_or_none()

    async def get_by_provider_ref(
        self, provider: str, provider_ref: str, *, lock: bool = False
    ) -> Payment | None:
        stmt = select(Payment).where(
            Payment.provider == provider, Payment.provider_ref == provider_ref
        )
        if lock:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def pending_for_order(self, order_id: int, method: PaymentMethod | None = None) -> list[Payment]:
        stmt = select(Payment).where(
            Payment.order_id == order_id,
            Payment.status.in_([PaymentStatus.PENDING, PaymentStatus.AWAITING_REVIEW]),
        )
        if method:
            stmt = stmt.where(Payment.method == method)
        return list((await self.session.execute(stmt)).scalars())

    async def user_payments(self, user_id: int, *, limit: int = 10) -> list[Payment]:
        return list(
            (
                await self.session.execute(
                    select(Payment)
                    .where(Payment.user_id == user_id)
                    .order_by(Payment.created_at.desc())
                    .limit(limit)
                )
            ).scalars()
        )

    async def awaiting_review(self, limit: int = 20) -> list[Payment]:
        return list(
            (
                await self.session.execute(
                    select(Payment)
                    .where(Payment.status == PaymentStatus.AWAITING_REVIEW)
                    .order_by(Payment.created_at.asc())
                    .limit(limit)
                )
            ).scalars()
        )

    async def awaiting_review_count(self) -> int:
        return int(
            (
                await self.session.execute(
                    select(func.count(Payment.id)).where(Payment.status == PaymentStatus.AWAITING_REVIEW)
                )
            ).scalar_one()
        )

    async def add_event(self, **values) -> PaymentEvent:
        event = PaymentEvent(**values)
        self.session.add(event)
        await self.session.flush()
        return event

    async def event_exists(self, event_key: str) -> bool:
        return (
            await self.session.execute(
                select(func.count(PaymentEvent.id)).where(PaymentEvent.event_key == event_key)
            )
        ).scalar_one() > 0

    async def due_to_expire(self, now: datetime, limit: int = 100) -> list[Payment]:
        return list(
            (
                await self.session.execute(
                    select(Payment)
                    .where(
                        Payment.status == PaymentStatus.PENDING,
                        Payment.expires_at.is_not(None),
                        Payment.expires_at < now,
                    )
                    .order_by(Payment.expires_at)
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
            ).scalars()
        )

    async def count(self, *, status: PaymentStatus | None = None) -> int:
        stmt = select(func.count(Payment.id))
        if status:
            stmt = stmt.where(Payment.status == status)
        return int((await self.session.execute(stmt)).scalar_one())

    async def sum_verified(self, *, since: datetime | None = None) -> int:
        stmt = select(func.coalesce(func.sum(Payment.amount), 0)).where(
            Payment.status == PaymentStatus.VERIFIED
        )
        if since:
            stmt = stmt.where(Payment.verified_at >= since)
        return int((await self.session.execute(stmt)).scalar_one())
