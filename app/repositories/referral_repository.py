from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import ReferralCommissionStatus
from app.models import (
    PointTransaction,
    ReferralCommission,
    ReferralLevel,
    ReferralRelationship,
    User,
)


class ReferralRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def levels(self, *, active_only: bool = True) -> list[ReferralLevel]:
        stmt = select(ReferralLevel).order_by(ReferralLevel.min_volume)
        if active_only:
            stmt = stmt.where(ReferralLevel.is_active.is_(True))
        return list((await self.session.execute(stmt)).scalars())

    async def get_level(self, level_id: int, *, lock: bool = False) -> ReferralLevel | None:
        stmt = select(ReferralLevel).where(ReferralLevel.id == level_id)
        if lock:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def level_for_volume(self, volume: int) -> ReferralLevel | None:
        stmt = (
            select(ReferralLevel)
            .where(
                ReferralLevel.is_active.is_(True),
                ReferralLevel.min_volume <= volume,
                (ReferralLevel.max_volume.is_(None)) | (volume < ReferralLevel.max_volume),
            )
            .order_by(ReferralLevel.min_volume.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create_level(self, **values) -> ReferralLevel:
        obj = ReferralLevel(**values)
        self.session.add(obj)
        await self.session.flush()
        return obj

    async def get_relationship_by_referred(self, referred_id: int) -> ReferralRelationship | None:
        return (
            await self.session.execute(
                select(ReferralRelationship).where(ReferralRelationship.referred_id == referred_id)
            )
        ).scalar_one_or_none()

    async def create_relationship(self, **values) -> ReferralRelationship:
        rel = ReferralRelationship(**values)
        self.session.add(rel)
        await self.session.flush()
        return rel

    async def invited_count(self, referrer_id: int) -> int:
        return int(
            (
                await self.session.execute(
                    select(func.count(ReferralRelationship.id)).where(
                        ReferralRelationship.referrer_id == referrer_id
                    )
                )
            ).scalar_one()
        )

    async def invited_users(self, referrer_id: int, limit: int = 50) -> list[User]:
        return list(
            (
                await self.session.execute(
                    select(User)
                    .join(ReferralRelationship, ReferralRelationship.referred_id == User.id)
                    .where(ReferralRelationship.referrer_id == referrer_id)
                    .order_by(ReferralRelationship.created_at.desc())
                    .limit(limit)
                )
            ).scalars()
        )

    async def create_commission(self, **values) -> ReferralCommission:
        commission = ReferralCommission(**values)
        self.session.add(commission)
        await self.session.flush()
        return commission

    async def get_commission_by_order(self, order_id: int) -> ReferralCommission | None:
        return (
            await self.session.execute(
                select(ReferralCommission).where(ReferralCommission.order_id == order_id)
            )
        ).scalar_one_or_none()

    async def get_commission(self, commission_id: int, *, lock: bool = False) -> ReferralCommission | None:
        stmt = select(ReferralCommission).where(ReferralCommission.id == commission_id)
        if lock:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def commissions_for_referrer(
        self, referrer_id: int, *, limit: int = 20
    ) -> list[ReferralCommission]:
        return list(
            (
                await self.session.execute(
                    select(ReferralCommission)
                    .where(ReferralCommission.referrer_id == referrer_id)
                    .order_by(ReferralCommission.created_at.desc())
                    .limit(limit)
                )
            ).scalars()
        )

    async def claimable_commissions(self, referrer_id: int, now, *, lock: bool = False) -> list[ReferralCommission]:
        stmt = select(ReferralCommission).where(
            ReferralCommission.referrer_id == referrer_id,
            ReferralCommission.status == ReferralCommissionStatus.ACCRUED,
            ReferralCommission.claimable_at <= now,
        )
        if lock:
            stmt = stmt.with_for_update()
        return list((await self.session.execute(stmt)).scalars())

    async def commission_totals(self, referrer_id: int) -> dict[str, int]:
        rows = (
            await self.session.execute(
                select(
                    ReferralCommission.status,
                    func.count(ReferralCommission.id),
                    func.coalesce(func.sum(ReferralCommission.commission_amount), 0),
                )
                .where(ReferralCommission.referrer_id == referrer_id)
                .group_by(ReferralCommission.status)
            )
        ).all()
        result = {"accrued": 0, "claimed": 0, "reversed": 0, "count": 0}
        for status, count, total in rows:
            status_value = status.value if hasattr(status, "value") else str(status)
            result[status_value] = int(total)
            result["count"] += int(count)
        return result

    async def commissions_for_admin(
        self, *, status: ReferralCommissionStatus | None = None, limit: int = 20
    ) -> list[ReferralCommission]:
        stmt = select(ReferralCommission).order_by(ReferralCommission.created_at.desc()).limit(limit)
        if status:
            stmt = stmt.where(ReferralCommission.status == status)
        return list((await self.session.execute(stmt)).scalars())

    async def get_point_by_key(self, key: str) -> PointTransaction | None:
        return (
            await self.session.execute(
                select(PointTransaction).where(PointTransaction.idempotency_key == key)
            )
        ).scalar_one_or_none()

    async def add_points(self, **values) -> PointTransaction:
        entry = PointTransaction(**values)
        self.session.add(entry)
        await self.session.flush()
        return entry

    async def points_history(self, user_id: int, limit: int = 20) -> list[PointTransaction]:
        return list(
            (
                await self.session.execute(
                    select(PointTransaction)
                    .where(PointTransaction.user_id == user_id)
                    .order_by(PointTransaction.created_at.desc())
                    .limit(limit)
                )
            ).scalars()
        )
