from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import DiscountUsageStatus
from app.models import DiscountCode, DiscountUsage


class DiscountRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_code(self, code: str, *, lock: bool = False) -> DiscountCode | None:
        stmt = select(DiscountCode).where(DiscountCode.code == code.upper())
        if lock:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_id(self, code_id: int, *, lock: bool = False) -> DiscountCode | None:
        stmt = select(DiscountCode).where(DiscountCode.id == code_id)
        if lock:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create(self, **values) -> DiscountCode:
        obj = DiscountCode(**values)
        self.session.add(obj)
        await self.session.flush()
        return obj

    async def usage_count(self, code_id: int, user_id: int | None = None) -> int:
        stmt = select(func.count(DiscountUsage.id)).where(
            DiscountUsage.discount_code_id == code_id,
            DiscountUsage.status != DiscountUsageStatus.RELEASED,
        )
        if user_id is not None:
            stmt = stmt.where(DiscountUsage.user_id == user_id)
        return int((await self.session.execute(stmt)).scalar_one())

    async def add_usage(self, **values) -> DiscountUsage:
        usage = DiscountUsage(**values)
        self.session.add(usage)
        await self.session.flush()
        return usage

    async def get_usage_by_order(self, order_id: int, *, lock: bool = False) -> DiscountUsage | None:
        stmt = select(DiscountUsage).where(DiscountUsage.order_id == order_id)
        if lock:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_codes(self, *, active_only: bool = False, limit: int = 20) -> list[DiscountCode]:
        stmt = select(DiscountCode).order_by(DiscountCode.created_at.desc()).limit(limit)
        if active_only:
            stmt = stmt.where(DiscountCode.is_active.is_(True))
        return list((await self.session.execute(stmt)).scalars())

    async def user_codes(self, user_id: int, limit: int = 20) -> list[DiscountCode]:
        return list(
            (
                await self.session.execute(
                    select(DiscountCode)
                    .where(DiscountCode.owner_user_id == user_id)
                    .order_by(DiscountCode.created_at.desc())
                    .limit(limit)
                )
            ).scalars()
        )

    async def count_codes(self, *, active_only: bool = True) -> int:
        stmt = select(func.count(DiscountCode.id))
        if active_only:
            stmt = stmt.where(DiscountCode.is_active.is_(True))
        return int((await self.session.execute(stmt)).scalar_one())
