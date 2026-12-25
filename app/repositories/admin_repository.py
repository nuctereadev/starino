from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Admin, AdminAuditLog


class AdminRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_telegram_id(self, telegram_id: int) -> Admin | None:
        return (
            await self.session.execute(select(Admin).where(Admin.telegram_id == telegram_id))
        ).scalar_one_or_none()

    async def get_by_id(self, admin_id: int) -> Admin | None:
        return (await self.session.execute(select(Admin).where(Admin.id == admin_id))).scalar_one_or_none()

    async def list_all(self) -> list[Admin]:
        return list((await self.session.execute(select(Admin).order_by(Admin.created_at))).scalars())

    async def create(self, **values) -> Admin:
        admin = Admin(**values)
        self.session.add(admin)
        await self.session.flush()
        return admin

    async def audit(self, **values) -> AdminAuditLog:
        log = AdminAuditLog(**values)
        self.session.add(log)
        await self.session.flush()
        return log

    async def recent_audit(self, limit: int = 20) -> list[AdminAuditLog]:
        return list(
            (
                await self.session.execute(
                    select(AdminAuditLog).order_by(AdminAuditLog.created_at.desc()).limit(limit)
                )
            ).scalars()
        )
