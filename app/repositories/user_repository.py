from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User, UserVerification


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, user_id: int, *, lock: bool = False) -> User | None:
        stmt = select(User).where(User.id == user_id)
        if lock:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_telegram_id(self, telegram_id: int) -> User | None:
        return (
            await self.session.execute(select(User).where(User.telegram_id == telegram_id))
        ).scalar_one_or_none()

    async def get_by_username(self, username: str) -> User | None:
        return (
            await self.session.execute(
                select(User).where(func.lower(User.username) == username.lower().lstrip("@"))
            )
        ).scalar_one_or_none()

    async def get_by_referral_code(self, code: str) -> User | None:
        return (
            await self.session.execute(select(User).where(User.referral_code == code.upper()))
        ).scalar_one_or_none()

    async def search(self, query: str, limit: int = 10) -> list[User]:
        q = query.strip().lstrip("@")
        conditions = []
        if q.isdigit():
            conditions.append(User.telegram_id == int(q))
        conditions.append(func.lower(User.username) == q.lower())
        conditions.append(User.first_name.ilike(f"%{q}%"))
        stmt = select(User).where(or_(*conditions)).limit(limit)
        return list((await self.session.execute(stmt)).scalars())

    async def create(self, **values) -> User:
        user = User(**values)
        self.session.add(user)
        await self.session.flush()
        return user

    async def count(self, *, today_start=None, blocked: bool | None = None) -> int:
        stmt = select(func.count(User.id))
        if today_start is not None:
            stmt = stmt.where(User.created_at >= today_start)
        if blocked is not None:
            stmt = stmt.where(User.is_blocked == blocked)
        return int((await self.session.execute(stmt)).scalar_one())

    async def latest(self, limit: int = 10) -> list[User]:
        return list(
            (
                await self.session.execute(select(User).order_by(User.created_at.desc()).limit(limit))
            ).scalars()
        )

    async def latest_verification(self, user_id: int) -> UserVerification | None:
        return (
            await self.session.execute(
                select(UserVerification)
                .where(UserVerification.user_id == user_id)
                .order_by(UserVerification.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    async def pending_verification(self, user_id: int) -> UserVerification | None:
        return (
            await self.session.execute(
                select(UserVerification)
                .where(UserVerification.user_id == user_id)
                .where(UserVerification.status == "pending")
                .order_by(UserVerification.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    async def create_verification(self, **values) -> UserVerification:
        verification = UserVerification(**values)
        self.session.add(verification)
        await self.session.flush()
        return verification

    async def list_pending_verifications(self, limit: int = 20) -> list[UserVerification]:
        return list(
            (
                await self.session.execute(
                    select(UserVerification)
                    .where(UserVerification.status == "pending")
                    .order_by(UserVerification.created_at.asc())
                    .limit(limit)
                )
            ).scalars()
        )
