from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import ReviewStatus
from app.models import CustomerReview


class ReviewRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_for_order(self, order_id: int) -> CustomerReview | None:
        return (
            await self.session.execute(select(CustomerReview).where(CustomerReview.order_id == order_id))
        ).scalar_one_or_none()

    async def get(self, review_id: int, *, lock: bool = False) -> CustomerReview | None:
        stmt = select(CustomerReview).where(CustomerReview.id == review_id)
        if lock:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create(self, **values) -> CustomerReview:
        review = CustomerReview(**values)
        self.session.add(review)
        await self.session.flush()
        return review

    async def approved(self, limit: int = 5) -> list[CustomerReview]:
        return list(
            (
                await self.session.execute(
                    select(CustomerReview)
                    .where(CustomerReview.status == ReviewStatus.APPROVED)
                    .order_by(CustomerReview.created_at.desc())
                    .limit(limit)
                )
            ).scalars()
        )

    async def pending(self, limit: int = 20) -> list[CustomerReview]:
        return list(
            (
                await self.session.execute(
                    select(CustomerReview)
                    .where(CustomerReview.status == ReviewStatus.PENDING)
                    .order_by(CustomerReview.created_at.asc())
                    .limit(limit)
                )
            ).scalars()
        )

    async def approved_stats(self) -> tuple[int, float]:
        row = (
            await self.session.execute(
                select(func.count(CustomerReview.id), func.coalesce(func.avg(CustomerReview.rating), 0))
                .where(CustomerReview.status == ReviewStatus.APPROVED)
            )
        ).one()
        return int(row[0]), float(row[1])

    async def count_pending(self) -> int:
        return int(
            (
                await self.session.execute(
                    select(func.count(CustomerReview.id)).where(CustomerReview.status == ReviewStatus.PENDING)
                )
            ).scalar_one()
        )
