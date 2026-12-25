from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SystemSetting


class SettingsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def all(self) -> list[SystemSetting]:
        return list((await self.session.execute(select(SystemSetting).order_by(SystemSetting.key))).scalars())

    async def get(self, key: str) -> SystemSetting | None:
        return (
            await self.session.execute(select(SystemSetting).where(SystemSetting.key == key))
        ).scalar_one_or_none()

    async def upsert(self, key: str, values: dict) -> SystemSetting:
        setting = await self.get(key)
        if setting is None:
            setting = SystemSetting(key=key, **values)
            self.session.add(setting)
        else:
            for field, value in values.items():
                setattr(setting, field, value)
        await self.session.flush()
        return setting
